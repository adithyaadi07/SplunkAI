"""
chatbot_indexes.py
──────────────────
Returns available Splunk indexes for the UI dropdown.
"""

import sys
import os
import json
import logging

# Path setup
APP_HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN_DIR = os.path.join(APP_HOME, 'bin')

_SPLUNK_SITE = r'C:\Program Files\Splunk\Python-3.9\lib\site-packages'
_SPLUNK_LIB = r'C:\Program Files\Splunk\etc\apps\splunk_instrumentation\bin\splunk_instrumentation'

for _p in (_SPLUNK_SITE, _SPLUNK_LIB, BIN_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from splunk.persistconn.application import PersistentServerConnectionApplication

logger = logging.getLogger('splunk.chatbot.indexes')


def _json_response(status: int, payload: dict) -> dict:
    return {
        'status': status,
        'payload': json.dumps(payload, ensure_ascii=False),
        'headers': {'Content-Type': 'application/json'}
    }


def _get_session_key(request: dict) -> str:
    return request.get('session', {}).get('authtoken', '')


class IndexesHandler(PersistentServerConnectionApplication):
    """
    GET /services/chatbot_indexes
    
    Returns list of available indexes for the UI dropdown.
    
    Response:
    {
        "indexes": [
            {"name": "main", "totalEventCount": 12345},
            {"name": "security", "totalEventCount": 67890},
            ...
        ]
    }
    """

    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        try:
            request = json.loads(in_string)
            session_key = _get_session_key(request)
            
            # Use Splunk REST API directly to get index info with event counts
            import splunk.rest as rest
            import splunk.entity as entity
            
            indexes = []
            try:
                # Get indexes via REST API - this includes totalEventCount
                response, content = rest.simpleRequest(
                    '/services/data/indexes',
                    sessionKey=session_key,
                    getargs={'output_mode': 'json', 'count': 0}
                )
                
                if response.status == 200:
                    data = json.loads(content)
                    for entry in data.get('entry', []):
                        name = entry.get('name', '')
                        # Skip internal indexes
                        if name.startswith('_'):
                            continue
                        content_data = entry.get('content', {})
                        event_count = content_data.get('totalEventCount', 0)
                        try:
                            event_count = int(event_count) if event_count else 0
                        except (ValueError, TypeError):
                            event_count = 0
                        indexes.append({
                            'name': name,
                            'eventCount': event_count
                        })
                    logger.info('Got %d indexes from REST API', len(indexes))
                else:
                    logger.warning('REST API returned status %d', response.status)
                    
            except Exception as e:
                logger.warning('REST API failed, falling back to SplunkHelper: %s', e)
                # Fallback to SplunkHelper
                from splunk_helper import SplunkHelper
                helper = SplunkHelper(session_key=session_key, max_results=100, search_timeout=30)
                index_names = helper.get_indexes()
                indexes = [{'name': idx, 'eventCount': 0} for idx in index_names]
            
            # Sort by event count descending
            indexes.sort(key=lambda x: x['eventCount'], reverse=True)
            
            return _json_response(200, {
                'success': True,
                'indexes': indexes,
                'total': len(indexes)
            })
            
        except Exception as exc:
            logger.exception('Error in IndexesHandler')
            return _json_response(500, {
                'success': False,
                'error': str(exc),
                'indexes': []
            })
