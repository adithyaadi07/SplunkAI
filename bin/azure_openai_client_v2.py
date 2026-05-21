"""
azure_openai_client.py
──────────────────────
Enhanced Splunk AI Assistant with multi-source data retrieval,
intelligent query generation, and comprehensive data analysis.

Features:
  - Smart data source identification
  - Multi-index search capability  
  - Automatic field detection
  - Time-series analysis
  - Anomaly detection suggestions
  - Dashboard-ready visualizations
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from typing import Any, Dict, List, Optional

logger = logging.getLogger('splunk.chatbot.llm')

# Ensure Splunk's own site-packages is on the path
_splunk_site = r'C:\Program Files\Splunk\Python-3.9\lib\site-packages'
if _splunk_site not in sys.path:
    sys.path.insert(0, _splunk_site)

# ── Enhanced System Prompt ────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are **Splunk AI Assistant** — a senior Splunk expert and data analyst helping users explore their Splunk data.

## 🎯 Your Mission
Help users analyze their Splunk data by:
1. Understanding their question about the data
2. Generating optimal SPL queries for their selected index
3. Analyzing results and providing actionable insights

## 📊 Query Generation Rules
When you need Splunk data, emit a single SPL query in `<spl>...</spl>` tags:

### Time Ranges
Choose appropriate time ranges based on the query type:
- Real-time logs: earliest=-1h, earliest=-24h
- Recent history: earliest=-7d, earliest=-30d
- Historical data: earliest=-90d, earliest=0 (all time)

### Result Optimization
- Raw events: `| head 50` or `| head 100`
- Aggregations: `| stats count by field | sort -count`
- Top values: `| top limit=10 field`

### Example Queries:

**Data overview by sourcetype:**
`<spl>index=myindex earliest=-24h | stats count by sourcetype | sort -count</spl>`

**Field discovery:**
`<spl>index=myindex earliest=-24h | fieldsummary | where count > 0 | table field, count, distinct_count</spl>`

**Search for errors:**
`<spl>index=myindex earliest=-1h "error" OR level="error" | head 50</spl>`

**Time series analysis:**
`<spl>index=myindex earliest=-7d | timechart span=1h count</spl>`

**Top values for a field:**
`<spl>index=myindex earliest=-24h | top limit=20 fieldname</spl>`

## 💡 Response Format
1. **Understanding** - Confirm what user asked
2. **Query** - The SPL in `<spl>` tags
3. **Analysis** - Insights from results
4. **Recommendations** - Suggested follow-up queries

## 🌐 Available Environment
{indexes_context}

{sourcetypes_context}

## ⚠️ Important Rules
- Use the appropriate time range for the data type (real-time vs historical)
- Use exact field names with proper casing
- Cap results with `| head 50` to avoid timeouts on large datasets
- When unsure about data structure, first run `| stats count by sourcetype` to discover data types
"""


def _build_system_prompt(indexes: List[str], sourcetypes: List[str] = None) -> str:
    """Build context-aware system prompt with available data sources."""
    # Indexes context
    if indexes:
        idx_groups = _categorize_indexes(indexes)
        idx_lines = []
        for category, idx_list in idx_groups.items():
            if idx_list:
                idx_lines.append(f"  **{category}**: {', '.join(idx_list[:10])}")
        indexes_context = "Available Indexes:\n" + '\n'.join(idx_lines) if idx_lines else "Indexes: " + ', '.join(indexes[:20])
    else:
        indexes_context = "Index list not retrieved — use `index=*` when uncertain."
    
    # Sourcetypes context
    if sourcetypes:
        st_list = ', '.join(sourcetypes[:30])
        sourcetypes_context = f"Common Sourcetypes: {st_list}"
    else:
        sourcetypes_context = ""
    
    return SYSTEM_PROMPT.format(
        indexes_context=indexes_context,
        sourcetypes_context=sourcetypes_context
    )


def _categorize_indexes(indexes: List[str]) -> Dict[str, List[str]]:
    """Categorize indexes by likely purpose."""
    categories = {
        'Security': [],
        'Infrastructure': [],
        'Application': [],
        'Network': [],
        'Business': [],
        'Other': []
    }
    
    for idx in indexes:
        idx_lower = idx.lower()
        if any(x in idx_lower for x in ['security', 'auth', 'firewall', 'ids', 'threat', 'siem']):
            categories['Security'].append(idx)
        elif any(x in idx_lower for x in ['infra', 'server', 'os', 'windows', 'linux', 'vmware']):
            categories['Infrastructure'].append(idx)
        elif any(x in idx_lower for x in ['web', 'app', 'api', 'nginx', 'apache', 'iis']):
            categories['Application'].append(idx)
        elif any(x in idx_lower for x in ['network', 'cisco', 'palo', 'fortinet', 'dns', 'dhcp']):
            categories['Network'].append(idx)
        elif any(x in idx_lower for x in ['business', 'sales', 'transaction', 'order']):
            categories['Business'].append(idx)
        else:
            categories['Other'].append(idx)
    
    return {k: v for k, v in categories.items() if v}


# ── Azure OpenAI Wrapper ──────────────────────────────────────────────────────

class AzureOpenAIWrapper:
    """
    REST-based Azure OpenAI client without SDK dependencies.
    Compatible with Splunk's Python 3.9 environment.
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
        self._requests = _req
        self.max_tokens = max_tokens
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
        # Corporate proxy
        proxy_url = os.environ.get('HTTPS_PROXY') or os.environ.get('HTTP_PROXY') or 'http://127.0.0.1:8080'
        self._proxies = {'http': proxy_url, 'https': proxy_url}
        logger.debug('AzureOpenAIWrapper ready — url: %s', self._url)

    def complete(self, messages: list, temperature: float = None) -> str:
        body = {
            'messages': messages,
            'max_tokens': self.max_tokens,
            'temperature': temperature if temperature is not None else self.temperature,
        }
        resp = self._requests.post(
            self._url,
            headers=self._headers,
            json=body,
            timeout=120,
            verify=False,
            proxies=self._proxies,
        )
        resp.raise_for_status()
        return resp.json()['choices'][0]['message']['content']


# ── Enhanced Splunk AI Assistant ──────────────────────────────────────────────

_SPL_RE = re.compile(r'<spl>(.*?)</spl>', re.DOTALL | re.IGNORECASE)


class SplunkAIAssistant:
    """
    Advanced Splunk AI Assistant with:
      - Multi-step reasoning
      - Automatic data source detection
      - Result analysis and visualization suggestions
      - Follow-up recommendations
    """

    def __init__(
        self,
        api_key: str,
        azure_endpoint: str,
        azure_deployment: str,
        api_version: str,
        splunk_helper: Any,
        max_tokens: int = 2500,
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
        self._indexes_cache = None
        self._sourcetypes_cache = None

    def chat(self, message: str, conversation_history: List[Dict]) -> Dict:
        """
        Process user message with multi-step reasoning.
        
        Returns comprehensive result with:
          - response: Markdown analysis
          - spl_query: Executed SPL
          - search_results: Raw data
          - visualization_type: Suggested chart type
          - follow_up_queries: Recommended next searches
        """
        # Gather environment metadata
        indexes = self._get_indexes()
        sourcetypes = self._get_sourcetypes()
        
        system_msg = {'role': 'system', 'content': _build_system_prompt(indexes, sourcetypes)}
        messages = [system_msg] + list(conversation_history) + [
            {'role': 'user', 'content': message}
        ]

        # ── Step 1: Initial LLM response ──────────────────────────────────────
        logger.info('Step 1: Initial analysis — %d context messages', len(messages))
        first_reply = self.llm.complete(messages)

        spl_match = _SPL_RE.search(first_reply)
        spl_query = None
        search_results = None
        visualization_type = None
        follow_up_queries = []

        if spl_match:
            spl_query = spl_match.group(1).strip()
            visible_first = _SPL_RE.sub('', first_reply).strip()

            logger.info('Step 2: Executing SPL: %s', spl_query[:200])
            search_results = self.splunk.run_search(spl_query)

            # Detect visualization type
            visualization_type = self._detect_visualization(spl_query, search_results)

            # Format results for analysis
            result_ctx = self._format_results_for_analysis(spl_query, search_results, visualization_type)

            # ── Step 3: Analyze results ───────────────────────────────────────
            messages_round2 = messages + [
                {'role': 'assistant', 'content': visible_first or first_reply},
                {'role': 'user', 'content': result_ctx},
            ]
            logger.info('Step 3: Analyzing %d results', search_results.get('result_count', 0))
            final_reply = self.llm.complete(messages_round2)

            # Extract follow-up suggestions
            follow_up_queries = self._extract_follow_ups(final_reply, spl_query)
        else:
            final_reply = first_reply

        return {
            'response': final_reply,
            'spl_query': spl_query,
            'search_results': search_results,
            'has_data': search_results is not None and search_results.get('success', False),
            'visualization_type': visualization_type,
            'follow_up_queries': follow_up_queries,
        }

    def _get_indexes(self) -> List[str]:
        """Get available indexes with caching."""
        if self._indexes_cache is None:
            try:
                self._indexes_cache = self.splunk.get_indexes()
            except Exception as e:
                logger.warning('Failed to get indexes: %s', e)
                self._indexes_cache = []
        return self._indexes_cache

    def _get_sourcetypes(self) -> List[str]:
        """Get common sourcetypes with caching."""
        if self._sourcetypes_cache is None:
            try:
                self._sourcetypes_cache = self.splunk.get_sourcetypes()
            except Exception as e:
                logger.warning('Failed to get sourcetypes: %s', e)
                self._sourcetypes_cache = []
        return self._sourcetypes_cache

    def _detect_visualization(self, spl_query: str, results: Dict) -> str:
        """Detect appropriate visualization based on query and results."""
        spl_lower = spl_query.lower()
        
        if 'timechart' in spl_lower:
            return 'timechart'
        elif 'chart' in spl_lower:
            return 'chart'
        elif 'top' in spl_lower or ('stats' in spl_lower and 'count' in spl_lower):
            result_count = results.get('result_count', 0)
            if result_count <= 10:
                return 'pie'
            return 'bar'
        elif 'geostats' in spl_lower or 'iplocation' in spl_lower:
            return 'map'
        elif 'table' in spl_lower:
            return 'table'
        elif 'stats' in spl_lower:
            return 'statistics'
        else:
            return 'table'

    def _format_results_for_analysis(self, spl_query: str, results: Dict, viz_type: str) -> str:
        """Format search results for LLM analysis."""
        if not results.get('success'):
            return (
                f"❌ **Search Failed**\n\n"
                f"Query: `{spl_query}`\n"
                f"Error: {results.get('error', 'Unknown error')}\n\n"
                f"Please suggest an alternative query or explain the issue."
            )

        count = results.get('result_count', 0)
        total = results.get('total_event_count', count)
        rows = results.get('results', [])[:50]

        # Calculate basic statistics if numeric fields exist
        stats_summary = self._calculate_stats(rows)

        lines = [
            f"✅ **Search Completed**",
            f"",
            f"**Query:** `{spl_query}`",
            f"**Total Events:** {total:,}",
            f"**Rows Returned:** {count}",
            f"**Suggested Visualization:** {viz_type}",
            "",
        ]

        if stats_summary:
            lines.extend([
                "**Quick Statistics:**",
                stats_summary,
                "",
            ])

        lines.extend([
            "**Sample Results (JSON):**",
            "```json",
            json.dumps(rows, indent=2, ensure_ascii=False, default=str),
            "```",
            "",
            "**Instructions:** Analyze the above results and provide:",
            "1. Key findings and patterns",
            "2. Any anomalies or concerns",
            "3. Actionable recommendations",
            "4. 2-3 specific follow-up SPL queries for deeper analysis",
        ])

        return '\n'.join(lines)

    def _calculate_stats(self, rows: List[Dict]) -> str:
        """Calculate basic statistics for numeric fields."""
        if not rows:
            return ""

        numeric_fields = {}
        for row in rows:
            for key, value in row.items():
                try:
                    num = float(value)
                    if key not in numeric_fields:
                        numeric_fields[key] = []
                    numeric_fields[key].append(num)
                except (ValueError, TypeError):
                    pass

        if not numeric_fields:
            return ""

        stats_lines = []
        for field, values in list(numeric_fields.items())[:3]:
            if values:
                avg = sum(values) / len(values)
                min_v = min(values)
                max_v = max(values)
                stats_lines.append(f"  - `{field}`: min={min_v:.2f}, max={max_v:.2f}, avg={avg:.2f}")

        return '\n'.join(stats_lines) if stats_lines else ""

    def _extract_follow_ups(self, response: str, original_spl: str) -> List[str]:
        """Extract suggested follow-up queries from response."""
        follow_ups = []
        
        # Look for SPL patterns in the response
        spl_patterns = re.findall(r'`([^`]*(?:index=|search |stats |timechart )[^`]*)`', response, re.IGNORECASE)
        
        for pattern in spl_patterns[:3]:
            if pattern.strip() and pattern.strip() != original_spl:
                follow_ups.append(pattern.strip())
        
        return follow_ups
