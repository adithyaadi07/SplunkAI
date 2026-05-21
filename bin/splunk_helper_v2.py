"""
splunk_helper.py
────────────────
Enhanced Splunk Helper with multi-source data retrieval,
metadata discovery, and advanced search capabilities.

Features:
  - Multi-index search
  - Index and sourcetype discovery
  - Field metadata extraction
  - Search history tracking
  - Result caching (optional)
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger('splunk.chatbot.helper')

# ── Path Configuration ────────────────────────────────────────────────────────
_SPLUNK_PATHS = [
    r'C:\Program Files\Splunk\Python-3.9\lib\site-packages',
    r'C:\Program Files\Splunk\etc\apps\splunk_instrumentation\bin\splunk_instrumentation',
]
for p in _SPLUNK_PATHS:
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    import splunklib.client as client
    import splunklib.results as results
    SPLUNKLIB_AVAILABLE = True
except ImportError as e:
    logger.warning('splunklib not available: %s', e)
    SPLUNKLIB_AVAILABLE = False


class SplunkHelper:
    """
    Enhanced Splunk Helper for comprehensive data access and management.
    
    Capabilities:
      - Execute SPL searches with result parsing
      - Discover indexes and sourcetypes
      - Extract field metadata
      - Track search history for suggestions
    """

    def __init__(
        self,
        host: str,
        port: int,
        username: str,
        password: str,
        app: str = 'search',
        max_results: int = 1000,
    ) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.password = password
        self.app = app
        self.max_results = max_results
        
        self._service = None
        self._search_history: List[Dict] = []
        self._index_cache = None
        self._sourcetype_cache = None
        self._field_cache: Dict[str, List[str]] = {}

    @property
    def service(self):
        """Lazy connection to Splunk service."""
        if self._service is None:
            if not SPLUNKLIB_AVAILABLE:
                raise RuntimeError('splunklib is not available')
            
            logger.info('Connecting to Splunk at %s:%s', self.host, self.port)
            self._service = client.connect(
                host=self.host,
                port=self.port,
                username=self.username,
                password=self.password,
                app=self.app,
            )
        return self._service

    # ── Core Search ───────────────────────────────────────────────────────────

    def run_search(self, spl_query: str, earliest: str = None, latest: str = None) -> Dict:
        """
        Execute an SPL search and return structured results.
        
        Args:
            spl_query: The SPL query string
            earliest: Optional time override (e.g., '-24h')
            latest: Optional time override (e.g., 'now')
        
        Returns:
            Dict with success, results, result_count, error, and metadata
        """
        start_time = datetime.now()
        
        try:
            # Ensure query starts with 'search' command if not a generating command
            normalized = self._normalize_query(spl_query)
            
            # Build search kwargs
            search_kwargs = {
                'exec_mode': 'blocking',
                'count': self.max_results,
            }
            if earliest:
                search_kwargs['earliest_time'] = earliest
            if latest:
                search_kwargs['latest_time'] = latest

            logger.info('Executing search: %s', normalized[:200])
            job = self.service.jobs.create(normalized, **search_kwargs)

            # Collect results
            result_list = []
            reader = results.JSONResultsReader(job.results(output_mode='json'))
            for item in reader:
                if isinstance(item, dict):
                    # Clean internal fields
                    cleaned = {k: v for k, v in item.items() if not k.startswith('_') or k == '_time'}
                    result_list.append(cleaned)
                elif isinstance(item, results.Message):
                    logger.warning('Search message: %s', item.message)

            # Get job stats
            job_stats = {
                'event_count': int(job.content.get('eventCount', 0)),
                'result_count': int(job.content.get('resultCount', 0)),
                'scan_count': int(job.content.get('scanCount', 0)),
                'run_duration': float(job.content.get('runDuration', 0)),
            }

            # Track search history
            self._track_search(spl_query, len(result_list), job_stats.get('run_duration', 0))

            execution_time = (datetime.now() - start_time).total_seconds()

            return {
                'success': True,
                'results': result_list,
                'result_count': len(result_list),
                'total_event_count': job_stats['event_count'],
                'scan_count': job_stats['scan_count'],
                'run_duration': job_stats['run_duration'],
                'execution_time': execution_time,
                'query': normalized,
            }

        except Exception as e:
            logger.exception('Search failed: %s', e)
            execution_time = (datetime.now() - start_time).total_seconds()
            
            return {
                'success': False,
                'results': [],
                'result_count': 0,
                'error': str(e),
                'execution_time': execution_time,
                'query': spl_query,
            }

    def _normalize_query(self, spl_query: str) -> str:
        """Normalize SPL query for execution."""
        query = spl_query.strip()
        
        # Remove any leading 'search' if followed by another command
        if query.lower().startswith('search search'):
            query = query[7:]
        
        # Check if it's a generating command (doesn't need 'search' prefix)
        generating_commands = [
            'makeresults', 'inputlookup', 'inputcsv', 'metadata',
            'rest', 'tstats', 'mstats', 'eventcount', 'walklex',
        ]
        first_word = query.split()[0].lower() if query else ''
        
        if first_word not in generating_commands and not query.lower().startswith('search ') and not query.startswith('|'):
            query = f'search {query}'
        
        return query

    def _track_search(self, query: str, result_count: int, duration: float) -> None:
        """Track search in history for analytics."""
        self._search_history.append({
            'query': query,
            'result_count': result_count,
            'duration': duration,
            'timestamp': datetime.now().isoformat(),
        })
        # Keep last 100 searches
        if len(self._search_history) > 100:
            self._search_history = self._search_history[-100:]

    # ── Metadata Discovery ────────────────────────────────────────────────────

    def get_indexes(self, refresh: bool = False) -> List[str]:
        """Get list of available indexes."""
        if self._index_cache is None or refresh:
            try:
                indexes = self.service.indexes
                self._index_cache = [idx.name for idx in indexes if not idx.name.startswith('_')]
                logger.info('Discovered %d indexes', len(self._index_cache))
            except Exception as e:
                logger.warning('Failed to get indexes: %s', e)
                self._index_cache = []
        return self._index_cache

    def get_sourcetypes(self, refresh: bool = False, index: str = None) -> List[str]:
        """Get list of common sourcetypes."""
        cache_key = index or '_all_'
        
        if cache_key not in (self._sourcetype_cache or {}) or refresh:
            try:
                if index:
                    query = f'| metadata type=sourcetypes index={index} | fields sourcetype'
                else:
                    query = '| metadata type=sourcetypes | fields sourcetype | head 50'
                
                result = self.run_search(query)
                if result['success']:
                    sourcetypes = [r.get('sourcetype') for r in result['results'] if r.get('sourcetype')]
                else:
                    sourcetypes = []
                
                if self._sourcetype_cache is None:
                    self._sourcetype_cache = {}
                self._sourcetype_cache[cache_key] = sourcetypes
                logger.info('Discovered %d sourcetypes for %s', len(sourcetypes), cache_key)
            except Exception as e:
                logger.warning('Failed to get sourcetypes: %s', e)
                if self._sourcetype_cache is None:
                    self._sourcetype_cache = {}
                self._sourcetype_cache[cache_key] = []
        
        return (self._sourcetype_cache or {}).get(cache_key, [])

    def get_fields(self, index: str = None, sourcetype: str = None, refresh: bool = False) -> List[str]:
        """Get common fields for an index/sourcetype combination."""
        cache_key = f"{index or '*'}:{sourcetype or '*'}"
        
        if cache_key not in self._field_cache or refresh:
            try:
                conditions = []
                if index:
                    conditions.append(f'index={index}')
                if sourcetype:
                    conditions.append(f'sourcetype={sourcetype}')
                
                filter_str = ' '.join(conditions) if conditions else 'index=*'
                query = f'{filter_str} earliest=-1h | head 100 | fieldsummary | fields field'
                
                result = self.run_search(query)
                if result['success']:
                    fields = [r.get('field') for r in result['results'] if r.get('field') and not r['field'].startswith('_')]
                else:
                    fields = []
                
                self._field_cache[cache_key] = fields[:50]
                logger.info('Discovered %d fields for %s', len(fields), cache_key)
            except Exception as e:
                logger.warning('Failed to get fields: %s', e)
                self._field_cache[cache_key] = []
        
        return self._field_cache.get(cache_key, [])

    def get_index_summary(self, index: str) -> Dict:
        """Get summary statistics for an index."""
        try:
            query = f"""
            | tstats count where index={index} by _time span=1d
            | stats sum(count) as total_events, 
                    min(_time) as earliest_time, 
                    max(_time) as latest_time
            """
            result = self.run_search(query)
            
            if result['success'] and result['results']:
                summary = result['results'][0]
                return {
                    'index': index,
                    'total_events': int(summary.get('total_events', 0)),
                    'earliest_time': summary.get('earliest_time'),
                    'latest_time': summary.get('latest_time'),
                }
        except Exception as e:
            logger.warning('Failed to get index summary for %s: %s', index, e)
        
        return {'index': index, 'error': 'Failed to retrieve summary'}

    # ── Multi-Source Queries ──────────────────────────────────────────────────

    def search_multiple_indexes(self, base_query: str, indexes: List[str]) -> Dict:
        """
        Execute a search across multiple specific indexes.
        
        Args:
            base_query: Query without index specification
            indexes: List of indexes to search
            
        Returns:
            Combined results with per-index breakdown
        """
        index_filter = ' OR '.join([f'index={idx}' for idx in indexes])
        combined_query = f'({index_filter}) {base_query}'
        return self.run_search(combined_query)

    def correlate_events(
        self,
        index1: str,
        index2: str,
        join_field: str,
        query1: str = '*',
        query2: str = '*',
        time_range: str = '-1h',
    ) -> Dict:
        """
        Correlate events between two indexes based on a common field.
        
        Args:
            index1: First index
            index2: Second index
            join_field: Field to join on (e.g., 'src_ip', 'user')
            query1: Additional filter for first index
            query2: Additional filter for second index
            time_range: Time range for search
        
        Returns:
            Correlated results
        """
        query = f"""
        index={index1} {query1} earliest={time_range}
        | fields {join_field} _time _raw
        | join type=inner {join_field} [
            search index={index2} {query2} earliest={time_range}
            | fields {join_field} _time _raw
            | rename _time as related_time, _raw as related_raw
        ]
        | table _time, {join_field}, _raw, related_time, related_raw
        | head 100
        """
        return self.run_search(query)

    # ── Analytics Helpers ─────────────────────────────────────────────────────

    def get_top_values(self, index: str, field: str, limit: int = 10, time_range: str = '-24h') -> Dict:
        """Get top values for a field in an index."""
        query = f'index={index} earliest={time_range} | top limit={limit} {field}'
        return self.run_search(query)

    def get_rare_values(self, index: str, field: str, limit: int = 10, time_range: str = '-24h') -> Dict:
        """Get rare values for a field in an index."""
        query = f'index={index} earliest={time_range} | rare limit={limit} {field}'
        return self.run_search(query)

    def get_event_distribution(self, index: str, time_range: str = '-24h', span: str = '1h') -> Dict:
        """Get event count distribution over time."""
        query = f'index={index} earliest={time_range} | timechart span={span} count'
        return self.run_search(query)

    def get_error_summary(self, index: str, time_range: str = '-24h') -> Dict:
        """Get summary of error events."""
        query = f"""
        index={index} earliest={time_range} (error OR fail* OR exception OR critical)
        | stats count by sourcetype
        | sort -count
        | head 20
        """
        return self.run_search(query)

    # ── Utility ───────────────────────────────────────────────────────────────

    def get_search_history(self, limit: int = 20) -> List[Dict]:
        """Get recent search history."""
        return self._search_history[-limit:]

    def get_suggested_queries(self, context: str = None) -> List[str]:
        """
        Get suggested queries based on history and context.
        
        Args:
            context: Optional context like 'security', 'errors', etc.
        
        Returns:
            List of suggested SPL queries
        """
        suggestions = []
        
        # Common useful queries
        base_suggestions = [
            'index=* | stats count by index | sort -count',
            'index=* | stats count by sourcetype | sort -count',
            'index=* error OR exception | timechart count',
            'index=* | rare limit=20 host',
        ]
        
        context_queries = {
            'security': [
                'index=* (failed login OR authentication failure) | stats count by user, src_ip',
                'index=* action=blocked | stats count by src_ip | sort -count',
                'index=* | iplocation src_ip | stats count by Country',
            ],
            'errors': [
                'index=* error OR exception | stats count by sourcetype',
                'index=* level=error | timechart span=1h count by source',
                'index=* (500 OR 502 OR 503 OR 504) | stats count by host',
            ],
            'performance': [
                'index=* | stats avg(response_time) by host',
                'index=* | timechart avg(duration) by service',
                'index=* | stats perc90(latency) by endpoint',
            ],
        }
        
        suggestions.extend(base_suggestions)
        
        if context and context.lower() in context_queries:
            suggestions.extend(context_queries[context.lower()])
        
        # Add recent successful queries
        for search in reversed(self._search_history[-10:]):
            if search.get('result_count', 0) > 0:
                suggestions.append(search['query'])
        
        return list(dict.fromkeys(suggestions))[:15]  # Dedupe and limit

    def test_connection(self) -> Dict:
        """Test Splunk connection and return status."""
        try:
            info = self.service.info
            return {
                'success': True,
                'version': info.get('version'),
                'server_name': info.get('serverName'),
                'os_name': info.get('os_name'),
                'index_count': len(self.get_indexes()),
            }
        except Exception as e:
            return {
                'success': False,
                'error': str(e),
            }
