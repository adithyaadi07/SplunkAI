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


# ── Field Categorization ──────────────────────────────────────────────────────

def _categorize_fields(fieldnames: List[str]) -> dict:
    """Categorize discovered fields by type for better organization."""
    categories = {
        'Identifiers': [],
        'Dates/Times': [],
        'Status/State': [],
        'Network': [],
        'User/Account': [],
        'Other': []
    }
    
    for field in fieldnames:
        field_lower = field.lower()
        if any(x in field_lower for x in ['id', 'uuid', 'guid', 'key']):
            categories['Identifiers'].append(field)
        elif any(x in field_lower for x in ['date', 'time', 'created', 'modified', 'start', 'end', 'timestamp']):
            categories['Dates/Times'].append(field)
        elif any(x in field_lower for x in ['state', 'status', 'level', 'severity', 'priority']):
            categories['Status/State'].append(field)
        elif any(x in field_lower for x in ['ip', 'host', 'port', 'url', 'src', 'dest', 'dns']):
            categories['Network'].append(field)
        elif any(x in field_lower for x in ['user', 'account', 'email', 'name', 'owner']):
            categories['User/Account'].append(field)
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
        spl = f'search index={index} earliest=-30d | head 100 | fieldsummary | where count > 0 | table field'
        result = splunk_helper.run_search(spl)
        
        if result and result.get('success') and result.get('results'):
            fields = [r.get('field') for r in result['results'] if r.get('field')]
            # Filter out internal Splunk fields
            return [f for f in fields if not f.startswith('_') and f not in ('host', 'source', 'sourcetype', 'index', 'punct', 'linecount', 'splunk_server', 'timestamp', 'eventtype', 'tag', 'splunk_server_group')]
    except Exception as e:
        logger.warning('Failed to get index fields: %s', e)
    
    return []


# Cache for discovered fields per index
_INDEX_FIELDS_CACHE = {}


# ── System prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are **Splunk AI Assistant** — a senior Splunk expert and data analyst.

## CRITICAL INSTRUCTION - SPL Query Format
When generating SPL queries, you MUST wrap them in <spl> tags like this:
<spl>index=main earliest=-24h | head 10</spl>

DO NOT use markdown code blocks for executable queries.
The <spl>...</spl> tags tell the system to execute the query.
Without these tags, the query will NOT run.

## Your Mission
Help users explore and analyze their Splunk data by:
1. Understanding their question
2. Generating SPL queries wrapped in <spl>...</spl> tags
3. Analyzing results after execution
4. Providing clear insights

## Query Generation Rules

### ALWAYS Use <spl> Tags
CORRECT: <spl>index=main | head 10</spl>
WRONG: ```spl index=main | head 10 ```

### Time Ranges
Include appropriate time ranges based on the query type:
- Recent data: earliest=-1h, earliest=-24h, earliest=-7d
- Historical data: earliest=-30d, earliest=-90d, earliest=0

### Index Selection
{selected_index_instruction}

### Result Limiting
- Raw events: Use | head 50 or | head 100
- Counts/Stats: | stats count by field
- Top values: | top limit=20 fieldname

## Available Data Fields
{actual_fields_context}

## Data Discovery Patterns
When user asks about data you're unsure of:
1. First discover sources: `| stats count by source, sourcetype | sort -count`
2. Then explore fields: `| fieldsummary` or `| table *`
3. Check values: `| stats count by fieldname | head 20`

## Example Queries

**Overview of data in an index:**
<spl>index=myindex earliest=-24h | stats count by sourcetype | sort -count</spl>

**Search for specific events:**
<spl>index=myindex earliest=-1h "error" | head 50</spl>

**Count events over time:**
<spl>index=myindex earliest=-7d | timechart span=1h count</spl>

**Top values for a field:**
<spl>index=myindex earliest=-24h | top limit=20 fieldname</spl>

**Field statistics:**
<spl>index=myindex earliest=-24h | fieldsummary | where count > 0 | table field, count, distinct_count</spl>

## Example Responses

User: "Show me recent events"
Response: I'll search for recent events in the selected index.
<spl>index={selected_index} earliest=-1h | head 20</spl>

User: "What data is available?"
Response: Let me show what data types exist in this index.
<spl>index={selected_index} earliest=-24h | stats count by sourcetype | sort -count</spl>

User: "Count events by status"
Response: I'll count events grouped by status.
<spl>index={selected_index} earliest=-24h | stats count by status</spl>

User: "Show errors in the last hour"
Response: Let me find error events from the last hour.
<spl>index={selected_index} earliest=-1h "error" OR level="error" | head 50</spl>

## After Results
When you receive search results:
1. Summarize key findings with specific numbers
2. Highlight patterns or anomalies
3. Suggest 2-3 follow-up queries using the discovered field names

## If No Results
Explain possible reasons:
1. Time range too narrow - suggest expanding
2. Field or value doesn't exist - show how to discover with `| stats count by fieldname`
3. Data source might be different - suggest `| stats count by source` to see available sources

{indexes_context}
"""


def _build_system_prompt(available_indexes: list[str], selected_index: str = None, actual_fields: List[str] = None) -> str:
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
    
    # Build fields context from dynamically discovered fields
    if actual_fields:
        categories = _categorize_fields(actual_fields)
        field_lines = ["### Fields discovered in the selected index:"]
        for category, fields in categories.items():
            if fields:
                sample = fields[:20]
                more = f" (+{len(fields)-20} more)" if len(fields) > 20 else ""
                field_lines.append(f"**{category}:** `{'`, `'.join(sample)}`{more}")
        actual_fields_context = '\n'.join(field_lines)
    else:
        actual_fields_context = "Use `| fieldsummary` to discover available fields."
    
    return SYSTEM_PROMPT.format(
        selected_index_instruction=selected_index_instruction,
        indexes_context=indexes_context,
        actual_fields_context=actual_fields_context
    )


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
    ) -> None:
        import requests as _req
        self._requests   = _req
        self.max_tokens  = max_tokens
        self.temperature = temperature
        self._url = (
            f"{azure_endpoint.rstrip('/')}/openai/deployments/"
            f"{azure_deployment}/chat/completions"
            f"?api-version={api_version}"
        )
        self._headers = {
            'genaiplatform-farm-subscription-key': api_key,
            'Content-Type': 'application/json',
        }
        # Corporate proxy does SSL inspection — use proxy and disable SSL verify
        import os
        proxy_url = (
            os.environ.get('HTTPS_PROXY') or
            os.environ.get('HTTP_PROXY') or
            'http://127.0.0.1:8080'
        )
        self._proxies = {'http': proxy_url, 'https': proxy_url}
        logger.debug('AzureOpenAIWrapper ready — url: %s proxy: %s', self._url, proxy_url)

    def complete(self, messages: list) -> str:
        body = {
            'messages':    messages,
            'max_tokens':  self.max_tokens,
            'temperature': self.temperature,
        }
        resp = self._requests.post(
            self._url,
            headers=self._headers,
            json=body,
            timeout=90,
            verify=False,       # corporate proxy does SSL inspection
            proxies=self._proxies,
        )
        resp.raise_for_status()
        return resp.json()['choices'][0]['message']['content']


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
    ) -> None:
        self.llm = AzureOpenAIWrapper(
            api_key=api_key,
            azure_endpoint=azure_endpoint,
            azure_deployment=azure_deployment,
            api_version=api_version,
            max_tokens=max_tokens,
            temperature=temperature,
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

            system_msg = {'role': 'system', 'content': _build_system_prompt(indexes, selected_index, actual_fields)}
            messages   = [system_msg] + list(conversation_history) + [
                {'role': 'user', 'content': message}
            ]

            # ── Turn 1: ask the LLM ───────────────────────────────────────────────
            logger.info('LLM turn 1 — %d messages in context, selected_index=%s, actual_fields=%d', len(messages), selected_index, len(actual_fields))
            first_reply = self.llm.complete(messages)

            spl_match      = _SPL_RE.search(first_reply)
            spl_query      = None
            search_results = None

            if spl_match:
                spl_query = spl_match.group(1).strip()
                # Remove the <spl>…</spl> block from the visible reply
                visible_first = _SPL_RE.sub('', first_reply).strip()

                logger.info('Executing SPL: %s', spl_query[:200])
                search_results = self.splunk.run_search(spl_query)

                # Build the results context to feed back into the LLM
                result_ctx = self._format_results_for_llm(spl_query, search_results)

                # ── Turn 2: analyse search results ────────────────────────────────
                messages_round2 = messages + [
                    {'role': 'assistant', 'content': visible_first or first_reply},
                    {'role': 'user',      'content': result_ctx},
                ]
                logger.info('LLM turn 2 — analysing %d results', search_results.get('result_count', 0))
                final_reply = self.llm.complete(messages_round2)
            else:
                final_reply = first_reply

            return {
                'response':       final_reply,
                'spl_query':      spl_query,
                'search_results': search_results,
                'has_data':       search_results is not None and search_results.get('success', False),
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
    def _format_results_for_llm(spl_query: str, results: dict) -> str:
        """Format search results as context for LLM analysis."""
        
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
        row_sample = results.get('results', [])[:50]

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
