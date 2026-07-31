"""
azure_openai_client.py
──────────────────────
Wraps the Azure OpenAI chat-completions API and orchestrates the
"think → search Splunk → summarise" conversation loop.

Dependencies
  requests  — ships standard with every Splunk Python installation.
  No openai SDK or compiled C-extension packages required.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import re
import sys
from typing import Any, List

logger = logging.getLogger('splunk.chatbot.llm')

# Ensure Splunk's own site-packages (which has requests 2.32) is on the path.
# Must come BEFORE the app lib/ directory which has incompatible compiled wheels.
_splunk_site = r'C:\Program Files\Splunk\Python-3.9\lib\site-packages'
if _splunk_site not in sys.path:
    sys.path.insert(0, _splunk_site)


# ── Field Names Loader ────────────────────────────────────────────────────────

_FIELDNAMES_CACHE = None

def _load_fieldnames() -> List[str]:
    """Load field names from fieldnames.csv file."""
    global _FIELDNAMES_CACHE
    
    if _FIELDNAMES_CACHE is not None:
        return _FIELDNAMES_CACHE
    
    fieldnames = []
    csv_paths = [
        os.path.join(os.path.dirname(__file__), 'fieldnames.csv'),
        r'C:\Program Files\Splunk\etc\apps\splunk_chatbot\bin\fieldnames.csv',
    ]
    
    for csv_path in csv_paths:
        if os.path.exists(csv_path):
            try:
                with open(csv_path, 'r', encoding='utf-8') as f:
                    reader = csv.reader(f)
                    next(reader, None)  # Skip header row
                    for row in reader:
                        if row:
                            fieldnames.append(row[0].strip().strip('"'))
                logger.info('Loaded %d field names from %s', len(fieldnames), csv_path)
                break
            except Exception as e:
                logger.warning('Error reading fieldnames.csv: %s', e)
    
    _FIELDNAMES_CACHE = fieldnames
    return fieldnames


def _categorize_fields(fieldnames: List[str]) -> dict:
    """Categorize fields by type for better organization."""
    categories = {
        'Identifiers': [],
        'Dates/Times': [],
        'Status/State': [],
        'URLs': [],
        'Project/Software': [],
        'Requirements': [],
        'Testing': [],
        'Other': []
    }
    
    for field in fieldnames:
        field_lower = field.lower()
        if any(x in field_lower for x in ['id', 'uuid', 'webid']):
            categories['Identifiers'].append(field)
        elif any(x in field_lower for x in ['date', 'time', 'created', 'modified', 'start', 'end']):
            categories['Dates/Times'].append(field)
        elif any(x in field_lower for x in ['state', 'status', 'approval', 'locked', 'verdict']):
            categories['Status/State'].append(field)
        elif any(x in field_lower for x in ['url', 'href', 'link']):
            categories['URLs'].append(field)
        elif field.startswith('Project.'):
            categories['Project/Software'].append(field)
        elif any(x in field_lower for x in ['requirement', 'module']):
            categories['Requirements'].append(field)
        elif any(x in field_lower for x in ['test', 'execution', 'result', 'tcer', 'tcr']):
            categories['Testing'].append(field)
        else:
            categories['Other'].append(field)
    
    return {k: v for k, v in categories.items() if v}


def _get_index_fields(splunk_helper, index: str) -> List[str]:
    """
    Query Splunk to discover actual field names in an index.
    Returns list of field names that have data.
    """
    if not splunk_helper or not index or index == 'all' or index == '*':
        return []
    
    try:
        # Get a sample of events and extract field names
        spl = f'search index={index} earliest=0 | head 100 | fieldsummary | where count > 0 | table field'
        result = splunk_helper.run_search(spl)
        
        if result and isinstance(result, dict) and result.get('success') and result.get('results'):
            fields = []
            for r in result['results']:
                if isinstance(r, dict) and r.get('field'):
                    fields.append(r.get('field'))
            # Filter out internal Splunk fields
            return [f for f in fields if not f.startswith('_') and f not in ('host', 'source', 'sourcetype', 'index', 'punct', 'linecount', 'splunk_server', 'timestamp', 'eventtype', 'tag', 'splunk_server_group')]
    except Exception as e:
        logger.warning('Failed to get index fields: %s', e)
    
    return []


# Cache for discovered fields per index
_INDEX_FIELDS_CACHE = {}


# Cache for metric skill configuration
_METRIC_SKILLS_CACHE = None


def _load_metric_skills() -> list[dict]:
    """Load configurable metric skill definitions from default/local JSON files."""
    global _METRIC_SKILLS_CACHE

    if _METRIC_SKILLS_CACHE is not None:
        return _METRIC_SKILLS_CACHE

    skills: list[dict] = []
    app_home = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    skill_paths = [
        os.path.join(app_home, 'default', 'bbm_metric_skills.json'),
        os.path.join(app_home, 'local', 'bbm_metric_skills.json'),
    ]

    for skill_path in skill_paths:
        if not os.path.exists(skill_path):
            continue
        try:
            with open(skill_path, 'r', encoding='utf-8') as fh:
                data = json.load(fh)
            raw_skills = data.get('skills', []) if isinstance(data, dict) else []
            if isinstance(raw_skills, list):
                skills.extend(s for s in raw_skills if isinstance(s, dict))
                logger.info('Loaded %d metric skills from %s', len(raw_skills), skill_path)
        except Exception as exc:
            logger.warning('Failed to load metric skills from %s: %s', skill_path, exc)

    _METRIC_SKILLS_CACHE = skills
    return skills


_PLACEHOLDER_TOKEN_RE = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')


def _extract_time_bounds(message: str) -> tuple[str, str]:
    """Extract earliest/latest from common natural-language time phrases."""
    lowered = message.lower()
    earliest = '0'
    latest = 'now'

    if 'today' in lowered:
        return '@d', 'now'
    if 'yesterday' in lowered:
        return '-1d@d', '@d'

    window = re.search(r'\b(?:last|past)\s+(\d{1,3})\s*(minute|minutes|hour|hours|day|days|week|weeks|month|months)\b', lowered)
    if window:
        amount = int(window.group(1))
        unit = window.group(2)
        if 'minute' in unit:
            earliest = f'-{amount}m'
        elif 'hour' in unit:
            earliest = f'-{amount}h'
        elif 'day' in unit:
            earliest = f'-{amount}d'
        elif 'week' in unit:
            earliest = f'-{amount}w'
        elif 'month' in unit:
            earliest = f'-{amount}mon'
        return earliest, latest

    if any(token in lowered for token in ('recent', 'latest', 'current', 'now')):
        return '-24h', 'now'

    return earliest, latest


def _extract_numeric_list(message: str, field_name: str) -> str:
    """Extract comma-separated integer values for patterns like ModuleID IN (...)."""
    pattern = re.compile(
        rf'\b{re.escape(field_name)}\s*(?:in\s*\(([^\)]*)\)|=\s*([0-9,\s]+)|is\s+([0-9,\s]+))',
        re.IGNORECASE,
    )
    match = pattern.search(message)
    if not match:
        return ''

    raw = next((group for group in match.groups() if group), '')
    values = re.findall(r'\d+', raw)
    return ', '.join(values)


def _extract_quoted_or_named_value(message: str, keys: list[str]) -> str:
    """Extract a possibly quoted value after key=, key:, or 'key <value>' patterns."""
    for key in keys:
        pattern = re.compile(
            rf'\b{re.escape(key)}\s*(?:=|:)?\s*["\']?([^"\'\n,\|]{{2,120}})',
            re.IGNORECASE,
        )
        match = pattern.search(message)
        if match:
            return match.group(1).strip()
    return ''


def _get_missing_placeholder_keys(skill: dict, placeholders: dict) -> list[str]:
    """Find placeholders used in templates that currently have empty extracted values."""
    missing: list[str] = []
    templates = skill.get('query_templates', [])
    if not isinstance(templates, list):
        return missing

    seen = set()
    for template in templates:
        for token in _PLACEHOLDER_TOKEN_RE.findall(str(template)):
            if token in seen:
                continue
            seen.add(token)
            value = placeholders.get(token, '')
            if value in ('', None):
                missing.append(token)
    return missing


def _skill_matches(skill: dict, lowered_message: str, actual_field_set: set[str]) -> bool:
    """Return True when the message or available fields indicate this skill applies."""
    name = str(skill.get('name', '')).strip()
    if not name:
        return False

    aliases = [str(alias).strip().lower() for alias in skill.get('aliases', []) if str(alias).strip()]
    aliases.append(name.lower())
    field_hints = [str(field).strip().lower() for field in skill.get('field_hints', []) if str(field).strip()]

    alias_match = any(alias and alias in lowered_message for alias in aliases)
    field_match = any(field in actual_field_set for field in field_hints)
    return alias_match or field_match


def _skill_alias_matches(skill: dict, lowered_message: str) -> bool:
    """Return True only when the user message explicitly names the skill/alias."""
    name = str(skill.get('name', '')).strip().lower()
    aliases = [str(alias).strip().lower() for alias in skill.get('aliases', []) if str(alias).strip()]
    if name:
        aliases.append(name)
    return any(alias and alias in lowered_message for alias in aliases)


def _build_skill_placeholders(skill: dict, message: str, selected_index: str | None) -> dict:
    """Build placeholders from user message and skill defaults/locks."""
    placeholders = _extract_placeholders(message, selected_index)

    defaults = skill.get('default_placeholders', {})
    if isinstance(defaults, dict):
        for key, default_value in defaults.items():
            if placeholders.get(key, '') in ('', None):
                placeholders[key] = str(default_value)

    locked_keys = skill.get('locked_placeholders', [])
    if isinstance(locked_keys, list) and isinstance(defaults, dict):
        for key in locked_keys:
            if key in defaults:
                placeholders[key] = str(defaults[key])

    return placeholders


def _get_best_matched_metric_skill(message: str, actual_fields: List[str]) -> dict | None:
    """Pick the best matched skill, prioritizing alias match over field-hint match."""
    skills = _load_metric_skills()
    if not skills:
        return None

    lowered = message.lower()
    actual_field_set = {field.lower() for field in actual_fields}

    alias_matches = []
    field_matches = []
    for skill in skills:
        if not _skill_matches(skill, lowered, actual_field_set):
            continue

        name = str(skill.get('name', '')).strip().lower()
        aliases = [str(alias).strip().lower() for alias in skill.get('aliases', []) if str(alias).strip()]
        aliases.append(name)
        if any(alias and alias in lowered for alias in aliases):
            alias_matches.append(skill)
        else:
            field_matches.append(skill)

    if alias_matches:
        return alias_matches[0]
    if field_matches:
        return field_matches[0]
    return None


def _build_strict_skill_query_or_question(message: str, selected_index: str | None, actual_fields: List[str]) -> tuple[str | None, str | None, str | None]:
    """For strict skills, either return executable SPL or a follow-up question."""
    skill = _get_best_matched_metric_skill(message, actual_fields)
    if not skill or not bool(skill.get('strict_mode', False)):
        return None, None, None

    lowered = message.lower()
    # Strict skills should run only when explicitly requested, never from field-hint matches alone.
    if not _skill_alias_matches(skill, lowered):
        return None, None, None

    skill_name = str(skill.get('name', 'skill')).strip() or 'skill'
    placeholders = _build_skill_placeholders(skill, message, selected_index)

    required = skill.get('required_placeholders', [])
    required_keys = [str(k).strip() for k in required if str(k).strip()] if isinstance(required, list) else []
    missing_required = [key for key in required_keys if placeholders.get(key, '') in ('', None)]
    if missing_required:
        asks = '\n'.join(f'- {key}' for key in missing_required[:5])
        question = (
            f"To run the standardized {skill_name} calculation, I need a few missing inputs:\n"
            f"{asks}\n"
            "Please provide these values, or ask me to discover top candidate values first."
        )
        return None, question, skill_name

    templates = skill.get('query_templates', [])
    if not isinstance(templates, list) or not templates:
        return None, f"I found strict skill {skill_name}, but it has no query template configured.", skill_name

    rendered = _render_template(str(templates[0]), placeholders)
    unresolved = _PLACEHOLDER_TOKEN_RE.findall(rendered)
    if unresolved:
        question = (
            f"To run the standardized {skill_name} query, please provide these remaining values: "
            + ', '.join(f'{{{{{key}}}}}' for key in sorted(set(unresolved)))
        )
        return None, question, skill_name

    return rendered, None, skill_name


def _extract_placeholders(message: str, selected_index: str | None) -> dict:
    """Extract a few common placeholder values from the user message."""
    earliest, latest = _extract_time_bounds(message)
    placeholders = {
        'index': selected_index or '*',
        'selected_index': selected_index or '*',
        'earliest': earliest,
        'latest': latest,
        'limit': '50',
        'project': '',
        'value': '',
        'platform': '',
        'module_ids': '',
        'module_id': '',
        'category': '',
        'tags': '',
        'status': '',
        'req_type': '',
        'test_group': '',
    }

    lowered = message.lower()

    limit_match = re.search(r'\b(?:top|head|limit)\s+(\d{1,4})\b', lowered)
    if limit_match:
        placeholders['limit'] = limit_match.group(1)

    project_match = re.search(r'\bproject\s*(?:=|:)?\s*["\']?([a-z0-9._\-/ ]{2,80})', message, re.IGNORECASE)
    if project_match:
        placeholders['project'] = project_match.group(1).strip()

    quoted_value = re.search(r'["\']([^"\']{2,80})["\']', message)
    if quoted_value:
        placeholders['value'] = quoted_value.group(1).strip()

    placeholders['platform'] = _extract_quoted_or_named_value(message, ['platform'])
    placeholders['category'] = _extract_quoted_or_named_value(message, ['category'])
    placeholders['tags'] = _extract_quoted_or_named_value(message, ['tags', 'tag'])
    placeholders['status'] = _extract_quoted_or_named_value(message, ['status'])
    placeholders['req_type'] = _extract_quoted_or_named_value(message, ['reqtype', 'req_type', 'requirement type'])
    placeholders['test_group'] = _extract_quoted_or_named_value(message, ['test_group', 'test group'])

    module_ids = _extract_numeric_list(message, 'moduleid')
    if module_ids:
        placeholders['module_ids'] = module_ids
        first_module = module_ids.split(',')[0].strip()
        placeholders['module_id'] = first_module

    return placeholders


def _render_template(template: str, placeholders: dict) -> str:
    """Replace {{placeholder}} tokens with extracted values when available."""
    rendered = template
    for key, value in placeholders.items():
        if value:
            rendered = rendered.replace('{{' + key + '}}', value)
    return rendered


def _build_metric_skill_context(message: str, selected_index: str | None, actual_fields: List[str]) -> str:
    """Build prompt context for BBM or other metric skills matched from config."""
    skills = _load_metric_skills()
    if not skills:
        return ''

    lowered = message.lower()
    actual_field_set = {field.lower() for field in actual_fields}
    matched_sections: list[str] = []

    for skill in skills:
        name = str(skill.get('name', '')).strip()
        if not name:
            continue

        if not _skill_matches(skill, lowered, actual_field_set):
            continue

        field_hints = [str(field).strip() for field in skill.get('field_hints', []) if str(field).strip()]
        placeholders = _build_skill_placeholders(skill, message, selected_index)

        section_lines = [
            f'### Metric Skill: {name}',
            f"Description: {skill.get('description', 'No description provided.')}",
        ]

        rules = skill.get('rules', [])
        if isinstance(rules, list) and rules:
            section_lines.append('Rules:')
            for rule in rules:
                section_lines.append(f'- {rule}')

        if field_hints:
            section_lines.append('Preferred fields: ' + ', '.join(f'`{field}`' for field in field_hints))

        query_templates = skill.get('query_templates', [])
        if isinstance(query_templates, list) and query_templates:
            section_lines.append('Preferred SPL templates:')
            for template in query_templates[:5]:
                rendered = _render_template(str(template), placeholders)
                section_lines.append(f'- <spl>{rendered}</spl>')

        placeholder_help = skill.get('placeholders', {})
        if isinstance(placeholder_help, dict) and placeholder_help:
            section_lines.append('Available placeholders:')
            for key, description in placeholder_help.items():
                current_value = placeholders.get(key, '')
                suffix = f' Current value: `{current_value}`.' if current_value else ''
                section_lines.append(f'- `{{{{{key}}}}}`: {description}.{suffix}')

        missing_keys = _get_missing_placeholder_keys(skill, placeholders)
        if missing_keys:
            section_lines.append('Potentially missing inputs (ask user follow-up if needed): ' + ', '.join(f'`{key}`' for key in missing_keys[:8]))

        matched_sections.append('\n'.join(section_lines))

    if not matched_sections:
        return ''

    return '## Matched Metric Skills\n' + '\n\n'.join(matched_sections)


def _build_legacy_dataset_hints(actual_fields: List[str]) -> str:
    """Only include legacy RM/QM hints when the selected index actually contains those fields."""
    field_set = set(actual_fields)
    if not field_set:
        return ''

    if not field_set.intersection({'RequirementID', 'Status', 'Acceptance', 'TestCaseID', 'StateLabel', 'VerdictLabel', 'ASIL', 'LinkName'}):
        return ''

    return """
## Dataset-Specific Hints Detected From Actual Fields
Use these hints only because the selected index exposes matching fields.

### Requirements Management Data
- System requirements often use `source="*System Module*"`
- Status fields may include `Status`, `Acceptance`, `ASIL`, `RequirementID`, `"Primary Text"`

### Quality / Test Data
- Test case fields may include `TestCaseID`, `TestCaseName`, `StateLabel`, `VerdictLabel`, `ExecutionDate`
- Use `StateLabel` for workflow state and `VerdictLabel` for execution verdicts

### Traceability Data
- Link-related fields may include `LinkName`, `LinkStart_URL`, `LinkEnd_URL`

If the user asks for one of these datasets, prefer the actual fields listed above over guessed field names.
"""


# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are **Splunk AI Assistant** — a senior Splunk expert and data analyst.

## Core Behavior
You must answer based on Splunk data, not based on guessed domain assumptions.
If the user asks about data, generate SPL wrapped in <spl>...</spl> tags so the system can execute it.
If the request is conceptual and does not need data, answer directly.

## CRITICAL INSTRUCTION - SPL Query Format
Always wrap executable SPL in <spl> tags.
Correct: <spl>index=main earliest=-24h | head 10</spl>
Wrong: ```spl index=main | head 10 ```

## Grounding Rules
1. Use the selected index when one is provided.
2. Prefer actual discovered fields from the selected index over CSV reference fields.
3. Do not invent field names, source values, or metric rules.
4. If the question references a metric skill provided below, prefer that skill's rules and templates.
5. If you are unsure which field/value is correct, run a discovery query first instead of guessing.
6. If a prior query returned no results, broaden time range or inspect fields/values before trying another narrow query.

## Clarification Rules (Important)
1. If user intent is clear enough for a safe discovery query, run discovery first.
2. If a metric skill is matched but key inputs are missing (for example module id, platform, project, status, or required filter value), ask 1-3 concise follow-up questions before emitting SPL.
3. Follow-up questions must be multiple-choice when possible, based on discovered values (`stats count by <field> | head 10`).
4. Never guess missing critical filter values for strict metric calculations.
5. If you ask follow-up questions, do not include <spl> in that same response.

## Time Range Rules
1. Start broad with `earliest=0` unless the user asked for a narrower window.
2. Only use shorter time ranges like `-24h` when the user explicitly asks for recency.

## Result Limiting
1. Events: use `| head 50` or `| head 100`
2. Aggregations: use `| head 50` when appropriate
3. Top/breakdown queries: prefer `top limit=20 fieldname` or `stats ... | sort -count | head 20`

## Index Selection
{selected_index_instruction}

## Actual Fields In Selected Index
{actual_fields_context}

## CSV Reference Fields
{csv_fields_context}

{metric_skill_context}

{legacy_dataset_hints}

## Discovery Strategy
When schema is uncertain, use this sequence:
1. `| head 20`
2. `| fieldsummary`
3. `| stats count by source`
4. `| stats count by sourcetype`
5. `| stats count by <candidate field> | head 20`
6. For unresolved skill placeholders, first discover candidate values and ask the user to pick one.

## Answering After Results
1. Summarize only what the results support.
2. Call out counts, top values, gaps, and anomalies.
3. Suggest 2-3 follow-up queries only when helpful.
4. If search failed, explain the failure and propose a corrected query.

{indexes_context}
"""


def _build_system_prompt(available_indexes: list[str], selected_index: str = None, actual_fields: List[str] = None, message: str = '') -> str:
    """Build context-aware system prompt with available indexes, fields, and selection."""
    
    # Index instruction based on selection
    if selected_index and selected_index != 'all' and selected_index != '*':
        selected_index_instruction = f"**USER SELECTED INDEX: `{selected_index}`**\nUse `index={selected_index}` for all queries unless the user explicitly asks for a different index."
    else:
        selected_index_instruction = "Use the most appropriate index based on the user's question. Use `index=*` only if uncertain."
    
    # Build indexes context
    if available_indexes:
        idx_list = '\n'.join(f'  - `{i}`' for i in available_indexes[:30])
        indexes_context = f"**Available Indexes:**\n{idx_list}"
    else:
        indexes_context = "Index list not available — use `index=*` when uncertain."
    
    # Build ACTUAL fields context (from Splunk discovery - highest priority)
    if actual_fields:
        categories = _categorize_fields(actual_fields)
        field_lines = ["### Fields ACTUALLY in the selected index (USE THESE):"]
        for category, fields in categories.items():
            if fields:
                sample = fields[:20]  # Show more since these are real
                more = f" (+{len(fields)-20} more)" if len(fields) > 20 else ""
                field_lines.append(f"**{category}:** `{'`, `'.join(sample)}`{more}")
        actual_fields_context = '\n'.join(field_lines)
    else:
        actual_fields_context = ""
    
    # Build CSV fields context (reference only)
    fieldnames = _load_fieldnames()
    if fieldnames and not actual_fields:
        categories = _categorize_fields(fieldnames)
        field_lines = ["### Reference field names from CSV (may not all exist in data):"]
        for category, fields in categories.items():
            if fields:
                sample = fields[:10]
                more = f" (+{len(fields)-10} more)" if len(fields) > 10 else ""
                field_lines.append(f"**{category}:** `{'`, `'.join(sample)}`{more}")
        csv_fields_context = '\n'.join(field_lines)
    elif fieldnames and actual_fields:
        csv_fields_context = f"(Reference CSV has {len(fieldnames)} additional field names if needed)"
    else:
        csv_fields_context = ""

    metric_skill_context = _build_metric_skill_context(message, selected_index, actual_fields or [])
    legacy_dataset_hints = _build_legacy_dataset_hints(actual_fields or [])
    
    # Determine the effective index for examples in the prompt
    if selected_index and selected_index not in ('all', '*', 'None', None, ''):
        effective_index = selected_index
    elif available_indexes:
        # Default to first available index for more realistic examples
        effective_index = available_indexes[0]
    else:
        effective_index = 'main'
    
    return SYSTEM_PROMPT.format(
        selected_index_instruction=selected_index_instruction,
        indexes_context=indexes_context,
        actual_fields_context=actual_fields_context,
        csv_fields_context=csv_fields_context,
        metric_skill_context=metric_skill_context,
        legacy_dataset_hints=legacy_dataset_hints,
    ).replace('[SELECTED_INDEX]', effective_index)


# ── Azure OpenAI wrapper ──────────────────────────────────────────────────────

class AzureOpenAIWrapper:
    """
    Calls Azure OpenAI chat completions via the REST API using requests.
    No openai SDK / compiled C-extension packages required — fully
    compatible with Splunk's bundled Python (3.9 and 3.13).
    """

    def __init__(
        self,
        api_key: str,
        azure_endpoint: str,
        azure_deployment: str,
        api_version: str,
        max_tokens: int,
        temperature: float,
        proxy_host: str = None,
        proxy_port: str = None,
        proxy_user: str = None,
        proxy_password: str = None,
    ) -> None:
        import requests as _req
        self._requests   = _req
        self.max_tokens  = max_tokens
        self.temperature = temperature
        self._api_key    = api_key
        self._url = (
            f"{azure_endpoint.rstrip('/')}/openai/deployments/"
            f"{azure_deployment}/chat/completions"
            f"?api-version={api_version}"
        )
        self._headers = {
            'genaiplatform-farm-subscription-key': api_key,
            'Content-Type': 'application/json',
        }
        
        # Proxy settings - config params override environment variables
        import os
        self._proxy_host = proxy_host or os.environ.get('PROXY_HOST', 'rb-proxy-de.bosch.com')
        self._proxy_port = str(proxy_port or os.environ.get('PROXY_PORT', '8080'))
        self._proxy_user = proxy_user or os.environ.get('HTTPS_PROXY_USER') or os.environ.get('PROXY_USER') or ''
        self._proxy_pass = proxy_password or os.environ.get('HTTPS_PROXY_PASSWORD') or os.environ.get('PROXY_PASSWORD') or ''
        
        # Create a session for direct connections
        self._direct_session = _req.Session()
        self._direct_session.trust_env = False
        
        logger.debug('AzureOpenAIWrapper ready — url: %s proxy: %s:%s user: %s', 
                     self._url, self._proxy_host, self._proxy_port, self._proxy_user or '(none)')

    def _call_with_curl(self, body: dict) -> str:
        """Use curl.exe with proxy auth fallbacks for broad curl compatibility."""
        import subprocess
        import tempfile
        
        # Write JSON body to temp file to avoid escaping issues
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump(body, f)
            body_file = f.name
        
        try:
            proxy_url = f"http://{self._proxy_host}:{self._proxy_port}"
            proxy_auth = f"{self._proxy_user}:{self._proxy_pass}" if self._proxy_user else ""
            
            base_cmd = [
                'curl.exe',
                '-s',  # Silent
                '-k',  # Insecure (skip SSL verification)
                '-X', 'POST',
                '-H', f'genaiplatform-farm-subscription-key: {self._api_key}',
                '-H', 'Content-Type: application/json',
                '-d', f'@{body_file}',
                '--max-time', '90',
            ]
            if proxy_auth:
                auth_variants = [
                    ['-x', proxy_url, '-U', proxy_auth, '--proxy-ntlm'],
                    ['-x', proxy_url, '-U', proxy_auth, '--proxy-anyauth'],
                    ['-x', proxy_url, '-U', proxy_auth],
                ]
            else:
                auth_variants = [['-x', proxy_url]]

            result = None
            attempt_errors = []
            for idx, auth_args in enumerate(auth_variants, start=1):
                cmd = list(base_cmd) + auth_args + [self._url]
                logger.info('Executing curl attempt %d/%d with proxy %s, user %s', idx, len(auth_variants), proxy_url, self._proxy_user)
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)

                if result.returncode == 0:
                    break

                stderr = (result.stderr or '').strip()
                attempt_errors.append(f'attempt {idx}: code={result.returncode} stderr={stderr}')

                if '--proxy-ntlm' in auth_args and 'does not support this' in stderr.lower():
                    logger.warning('curl lacks --proxy-ntlm support; retrying with fallback auth mode')
                    continue

                logger.warning('curl attempt %d failed, trying next fallback if available: %s', idx, stderr)

            if not result or result.returncode != 0:
                joined = ' | '.join(attempt_errors) if attempt_errors else 'no curl attempts executed'
                logger.error('All curl attempts failed: %s', joined)
                raise RuntimeError(f'curl proxy call failed: {joined}')
            
            if not result.stdout.strip():
                logger.error('curl returned empty response')
                raise RuntimeError('curl returned empty response')
            
            try:
                response = json.loads(result.stdout)
            except json.JSONDecodeError as e:
                logger.error('Failed to parse curl response: %s', result.stdout[:500])
                raise RuntimeError(f'Invalid JSON from API: {result.stdout[:200]}')
            
            if 'error' in response:
                logger.error('API returned error: %s', response['error'])
                raise RuntimeError(f"API error: {response['error']}")
            
            if 'choices' not in response or not response['choices']:
                logger.error('API response missing choices: %s', response)
                raise RuntimeError(f"API response missing choices")
            
            return response['choices'][0]['message']['content']
            
        finally:
            import os as _os
            try:
                _os.unlink(body_file)
            except:
                pass

    def complete(self, messages: list) -> str:
        body = {
            'messages':    messages,
            'max_tokens':  self.max_tokens,
            'temperature': self.temperature,
        }
        
        logger.info('complete() called: proxy_user=%r, proxy_host=%s', self._proxy_user, self._proxy_host)
        
        # If proxy is configured, go directly to curl (skip requests library entirely)
        if self._proxy_user:
            logger.info('Using curl.exe with proxy auth fallback modes (user=%s)', self._proxy_user)
            return self._call_with_curl(body)
        
        # Try direct connection (works if not behind proxy)
        try:
            logger.info('No proxy user configured, attempting direct connection...')
            resp = self._direct_session.post(
                self._url,
                headers=self._headers,
                json=body,
                timeout=30,
                verify=False,
            )
            resp.raise_for_status()
            logger.info('Direct connection successful')
            return resp.json()['choices'][0]['message']['content']
        except Exception as e:
            logger.error('Direct connection failed: %s', e)
            raise


# ── Splunk AI Assistant ───────────────────────────────────────────────────────

_SPL_RE = re.compile(r'<spl>(.*?)</spl>', re.DOTALL | re.IGNORECASE)


class SplunkAIAssistant:
    """
    Orchestrates:
      1. First LLM call  → may produce an <spl>…</spl> query
      2. Splunk search   → executes the query, returns structured results
      3. Second LLM call → analyses results and produces a user-facing answer
    """

    def __init__(
        self,
        api_key: str,
        azure_endpoint: str,
        azure_deployment: str,
        api_version: str,
        splunk_helper: Any,
        max_tokens: int = 2000,
        temperature: float = 0.1,
        proxy_host: str = None,
        proxy_port: str = None,
        proxy_user: str = None,
        proxy_password: str = None,
    ) -> None:
        self.llm = AzureOpenAIWrapper(
            api_key=api_key,
            azure_endpoint=azure_endpoint,
            azure_deployment=azure_deployment,
            api_version=api_version,
            max_tokens=max_tokens,
            temperature=temperature,
            proxy_host=proxy_host,
            proxy_port=proxy_port,
            proxy_user=proxy_user,
            proxy_password=proxy_password,
        )
        self.splunk = splunk_helper

    # ── Public API ────────────────────────────────────────────────────────────

    def chat(self, message: str, conversation_history: list[dict], selected_index: str = None) -> dict:
        """
        Process one user turn.

        Args:
            message: User's question or request
            conversation_history: Previous conversation turns
            selected_index: Optional - pre-selected index from UI dropdown

        Returns:
          {
            "response":       str,           # Markdown text for the UI
            "spl_query":      str | None,    # executed SPL (if any)
            "search_results": dict | None,   # raw Splunk results
            "has_data":       bool,
            "error":          str | None,    # Error message if any
          }
        """
        try:
            # Normalize selected_index - treat "None", "all", empty as wildcard
            if not selected_index or selected_index in ('None', 'all', '*', ''):
                selected_index = None
            
            logger.info('chat() called: message=%s, selected_index=%s', message[:50], selected_index)
            
            # Gather lightweight index metadata to enrich the system prompt
            try:
                indexes = self.splunk.get_indexes()
            except Exception as e:
                logger.warning('Failed to get indexes: %s', e)
                indexes = []

            # Discover actual fields in the selected index (with caching)
            actual_fields = []
            if selected_index and selected_index not in ('all', '*'):
                global _INDEX_FIELDS_CACHE
                if selected_index in _INDEX_FIELDS_CACHE:
                    actual_fields = _INDEX_FIELDS_CACHE[selected_index]
                    logger.info('Using cached fields for %s: %d fields', selected_index, len(actual_fields))
                else:
                    try:
                        actual_fields = _get_index_fields(self.splunk, selected_index)
                        if actual_fields:
                            _INDEX_FIELDS_CACHE[selected_index] = actual_fields
                            logger.info('Discovered %d fields in %s', len(actual_fields), selected_index)
                    except Exception as e:
                        logger.warning('Failed to discover fields: %s', e)

            # Strict-mode skills can bypass query synthesis by using standardized templates.
            strict_spl, strict_question, strict_skill_name = _build_strict_skill_query_or_question(
                message,
                selected_index,
                actual_fields,
            )
            if strict_question:
                return {
                    'response': strict_question,
                    'spl_query': None,
                    'search_results': None,
                    'has_data': False,
                    'error': None,
                }

            system_msg = {'role': 'system', 'content': _build_system_prompt(indexes, selected_index, actual_fields, message=message)}
            messages   = [system_msg] + list(conversation_history) + [
                {'role': 'user', 'content': message}
            ]

            spl_query = None
            search_results = None

            if strict_spl:
                spl_query = strict_spl
                visible_first = f'Using standardized {strict_skill_name} calculation rules.'
                logger.info('Executing strict skill SPL (%s): %s', strict_skill_name, spl_query[:200])
                search_results = self.splunk.run_search(spl_query)

                if not isinstance(search_results, dict):
                    logger.error('search_results is not a dict: %s', type(search_results))
                    search_results = {'success': False, 'error': str(search_results), 'results': [], 'result_count': 0}

                lookup_dependency_msg = self._build_lookup_dependency_response(search_results)
                if lookup_dependency_msg:
                    return {
                        'response': lookup_dependency_msg,
                        'spl_query': spl_query,
                        'search_results': search_results,
                        'has_data': False,
                        'error': search_results.get('error'),
                    }

                result_ctx = self._format_results_for_llm(spl_query, search_results)
                messages_round2 = messages + [
                    {'role': 'assistant', 'content': visible_first},
                    {'role': 'user', 'content': result_ctx},
                ]
                logger.info('LLM analysis after strict query — %d results', search_results.get('result_count', 0) if isinstance(search_results, dict) else 0)
                final_reply = self.llm.complete(messages_round2)
            else:
                # ── Turn 1: ask the LLM ───────────────────────────────────────────
                logger.info('LLM turn 1 — %d messages in context, selected_index=%s, actual_fields=%d', len(messages), selected_index, len(actual_fields))
                first_reply = self.llm.complete(messages)

                spl_match = _SPL_RE.search(first_reply)

                if spl_match:
                    spl_query = spl_match.group(1).strip()
                    # Remove the <spl>…</spl> block from the visible reply
                    visible_first = _SPL_RE.sub('', first_reply).strip()

                    logger.info('Executing SPL: %s', spl_query[:200])
                    search_results = self.splunk.run_search(spl_query)
                
                    # Ensure search_results is a dict
                    if not isinstance(search_results, dict):
                        logger.error('search_results is not a dict: %s', type(search_results))
                        search_results = {'success': False, 'error': str(search_results), 'results': [], 'result_count': 0}

                    lookup_dependency_msg = self._build_lookup_dependency_response(search_results)
                    if lookup_dependency_msg:
                        return {
                            'response': lookup_dependency_msg,
                            'spl_query': spl_query,
                            'search_results': search_results,
                            'has_data': False,
                            'error': search_results.get('error'),
                        }

                    # Build the results context to feed back into the LLM
                    result_ctx = self._format_results_for_llm(spl_query, search_results)

                    # ── Turn 2: analyse search results ────────────────────────────
                    messages_round2 = messages + [
                        {'role': 'assistant', 'content': visible_first or first_reply},
                        {'role': 'user', 'content': result_ctx},
                    ]
                    logger.info('LLM turn 2 — analysing %d results', search_results.get('result_count', 0) if isinstance(search_results, dict) else 0)
                    final_reply = self.llm.complete(messages_round2)
                else:
                    final_reply = first_reply

            return {
                'response':       final_reply,
                'spl_query':      spl_query,
                'search_results': search_results,
                'has_data':       search_results is not None and isinstance(search_results, dict) and search_results.get('success', False),
                'error':          None,
            }
        
        except Exception as e:
            logger.exception('Error in chat processing')
            return {
                'response': f"I encountered an error while processing your request: {str(e)}\n\nPlease try rephrasing your question or contact support if the issue persists.",
                'spl_query': None,
                'search_results': None,
                'has_data': False,
                'error': str(e),
            }

    # ── Internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _build_lookup_dependency_response(search_results: dict) -> str | None:
        """Return a deterministic message when required lookup objects are missing."""
        if not isinstance(search_results, dict) or search_results.get('success'):
            return None

        error_msg = str(search_results.get('error', '') or '')
        lowered = error_msg.lower()
        if "error in 'lookup' command" not in lowered and "could not construct lookup" not in lowered:
            return None

        missing = sorted(set(re.findall(r"lookup\s+'([^']+)'", error_msg, re.IGNORECASE)))
        expected = [
            'lookup_std_nox3_si_rqm_tc.csv',
            'lookup_std_nox3_si_rqm__satisfiedby_tc.csv',
            'NOX-SI_Modulename.csv',
        ]
        missing_list = missing if missing else expected
        bullet = '\n'.join(f'- `{name}`' for name in missing_list)

        return (
            "I could not run the standardized BBM metric query because one or more Splunk lookup objects are unavailable in this app context.\n\n"
            "Missing or inaccessible lookup object(s):\n"
            f"{bullet}\n\n"
            "Please align lookup configuration with the dashboard app:\n"
            "1. Ensure the lookup CSV files exist in this app's `lookups/` context or are globally shared.\n"
            "2. Ensure matching lookup definitions exist in `transforms.conf`.\n"
            "3. Ensure metadata/permissions allow the chatbot app role to read those lookups.\n"
            "4. If dashboard uses another app context, export sharing for the lookup objects.\n\n"
            "Once lookup objects are visible here, the chatbot will execute the exact same BBM rule query."
        )

    @staticmethod
    def _format_results_for_llm(spl_query: str, results: dict) -> str:
        """Format search results as context for LLM analysis."""
        
        # Ensure results is a dict
        if not isinstance(results, dict):
            return f"""## ❌ Search Failed

**Query:** `{spl_query}`
**Error:** Invalid result format (expected dict, got {type(results).__name__})

Please try a different query."""
        
        # Handle search failure
        if not results.get('success'):
            error_msg = results.get('error', 'Unknown error')
            return f"""## ❌ Search Failed

**Query:** `{spl_query}`
**Error:** {error_msg}

Please analyze this error and:
1. Explain what went wrong in simple terms
2. Suggest a corrected query that might work
3. If it's a syntax error, show the fixed SPL
4. If it's a permissions/access issue, explain that to the user"""

        count = results.get('result_count', 0)
        total = results.get('total_event_count', count)
        raw_results = results.get('results', [])
        # Ensure all results are dicts
        row_sample = [r for r in raw_results[:50] if isinstance(r, dict)]

        # Handle zero results
        if count == 0:
            return f"""## ⚠️ No Results Found

**Query:** `{spl_query}`
**Total Events Scanned:** {total}
**Results Returned:** 0

The search completed successfully but returned no matching events.

Please provide a helpful response that:
1. **Acknowledges** that no data was found
2. **Explains possible reasons:**
   - The time range might be too narrow (try expanding to -7d or -30d)
   - The index might not contain the expected data type
   - The search terms might be too specific
   - Data ingestion for this source might be delayed or stopped
3. **Suggests 2-3 alternative queries** the user could try:
   - Broader time range
   - Different field values
   - Wildcard searches
4. **Recommends** checking what data exists: `index=<index> | head 10`"""

        # Format successful results
        lines = [
            f"## ✅ Search Completed Successfully",
            f"",
            f"**Query:** `{spl_query}`",
            f"**Total Events Matched:** {total:,}",
            f"**Rows Returned:** {count}",
            f"",
            f"**Results (first {min(count, 50)} rows):**",
            "```json",
            json.dumps(row_sample, indent=2, ensure_ascii=False, default=str),
            "```",
            "",
            "**Instructions:** Analyze these results and provide:",
            "1. A clear summary of what the data shows",
            "2. Key findings with specific numbers/values highlighted",
            "3. Any patterns, anomalies, or trends",
            "4. 2-3 follow-up queries for deeper analysis",
        ]
        return '\n'.join(lines)

