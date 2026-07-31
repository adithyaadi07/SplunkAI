"""
splunk_helper.py
────────────────
Utility class for running SPL searches and fetching Splunk metadata
(indexes, sourcetypes, fields) from within a Splunk REST handler.

Uses splunklib.client (ships with every Splunk installation) and the
session key passed in by the REST framework for authentication.
"""

from __future__ import annotations

import logging
import ssl
import sys
import os
import time
from typing import Any

# Add paths where splunklib can be found
_SPLUNK_LIB_PATHS = [
    r'C:\Program Files\Splunk\etc\apps\splunk_instrumentation\bin\splunk_instrumentation',
    r'C:\Program Files\Splunk\etc\apps\splunk_monitoring_console\bin\lib',
    r'C:\Program Files\Splunk\lib\python3.9\site-packages',
]
for _p in _SPLUNK_LIB_PATHS:
    if os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

logger = logging.getLogger('splunk.chatbot.search')

# splunklib is part of Splunk's standard Python environment
import splunklib.client  as splunk_client
import splunklib.results as splunk_results


class SplunkHelper:
    """
    Provides:
      • run_search(spl)       — execute a one-shot SPL query
      • get_indexes()         — list available indexes
      • get_sourcetypes(idx)  — list sourcetypes in an index
    """

    APP_NAME = 'splunk_chatbot'

    def __init__(
        self,
        session_key: str,
        host: str  = 'localhost',
        port: int  = 8089,
        scheme: str = 'https',
        max_results: int  = 500,
        search_timeout: int = 60,
    ) -> None:
        self.max_results    = max_results
        self.search_timeout = search_timeout

        # Connect using the current user's session token — no extra credentials needed.
        # Namespace is pinned to splunk_chatbot so lookups and knowledge objects
        # defined in this app are always resolvable during searches.
        self._service = splunk_client.connect(
            host=host,
            port=port,
            scheme=scheme,
            splunkToken=session_key,
            app=self.APP_NAME,
            owner='nobody',
            # Splunk's internal TLS uses a self-signed cert by default;
            # for production, replace with a proper CA bundle.
            verify=False,
        )

    # ── Search execution ──────────────────────────────────────────────────────

    def run_search(self, spl_query: str) -> dict:
        """
        Execute *spl_query* and return a result dict:
          {
            "success":           bool,
            "results":           list[dict],
            "result_count":      int,
            "total_event_count": int,
            "scan_count":        int,
            "error":             str | None,
          }
        """
        # Normalise query — raw SPL must not start with 'search' for most commands,
        # but 'search' prefix is safe to add if not already present and the query
        # doesn't start with a generating command (|).
        query = spl_query.strip()
        if not query.startswith('|') and not query.lower().startswith('search '):
            query = 'search ' + query

        try:
            job = self._service.jobs.create(
                query,
                exec_mode='normal',
                max_count=self.max_results,
                timeout=self.search_timeout + 30,   # Splunk-side TTL for the job
                app=self.APP_NAME,
                owner='nobody',
            )

            # Poll until done
            deadline = time.time() + self.search_timeout
            while not job.is_done():
                if time.time() > deadline:
                    job.cancel()
                    return self._err_result('Search timed out after %ds' % self.search_timeout)
                time.sleep(0.5)
                job.refresh()

            # Collect results
            rows: list[dict] = []
            reader = splunk_results.JSONResultsReader(
                job.results(output_mode='json', count=self.max_results)
            )
            for item in reader:
                if isinstance(item, dict):
                    # Strip noisy internal fields
                    cleaned = {
                        k: v for k, v in item.items()
                        if not k.startswith('_') or k == '_time'
                    }
                    rows.append(cleaned)

            return {
                'success':           True,
                'results':           rows,
                'result_count':      len(rows),
                'total_event_count': int(job['eventCount']),
                'scan_count':        int(job['scanCount']),
                'error':             None,
            }

        except Exception as exc:
            logger.exception('SPL search failed: %s', spl_query[:200])
            return self._err_result(str(exc))

    # ── Metadata helpers ──────────────────────────────────────────────────────

    def get_indexes(self) -> list[str]:
        """Return names of all visible Splunk indexes."""
        try:
            return [idx.name for idx in self._service.indexes if not idx.name.startswith('_')]
        except Exception as exc:
            logger.warning('Could not list indexes: %s', exc)
            return []

    def get_sourcetypes(self, index: str = '*') -> list[str]:
        """Return top sourcetypes found in *index* (max 50)."""
        result = self.run_search(
            f'index={index} earliest=-1h | stats count by sourcetype | sort -count | head 50'
        )
        if result['success']:
            return [r.get('sourcetype', '') for r in result['results'] if isinstance(r, dict) and r.get('sourcetype')]
        return []

    def get_fields(self, sourcetype: str) -> list[str]:
        """Return common fields for *sourcetype*."""
        result = self.run_search(
            f'sourcetype={sourcetype} earliest=-1h | fieldsummary maxvals=0 | fields field | head 50'
        )
        if result['success']:
            return [r.get('field', '') for r in result['results'] if isinstance(r, dict) and r.get('field')]
        return []

    # ── Internals ─────────────────────────────────────────────────────────────

    @staticmethod
    def _err_result(message: str) -> dict:
        return {
            'success':           False,
            'results':           [],
            'result_count':      0,
            'total_event_count': 0,
            'scan_count':        0,
            'error':             message,
        }
