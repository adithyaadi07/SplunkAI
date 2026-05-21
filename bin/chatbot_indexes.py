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
            
            from splunk_helper import SplunkHelper
            
            helper = SplunkHelper(
                session_key=session_key,
                max_results=100,
                search_timeout=30,
            )
            
            # Get list of indexes
            indexes = []
            try:
                index_names = helper.get_indexes()
                
                # Get event counts for each index
                count_result = helper.run_search('| eventcount summarize=false index=* | fields index count')
                count_map = {}
                if count_result.get('success'):
                    for row in count_result.get('results', []):
                        count_map[row.get('index', '')] = int(row.get('count', 0))
                
                for idx in index_names:
                    indexes.append({
                        'name': idx,
                        'eventCount': count_map.get(idx, 0)
                    })
                
                # Sort by event count descending
                indexes.sort(key=lambda x: x['eventCount'], reverse=True)
                
            except Exception as e:
                logger.warning('Error getting indexes: %s', e)
                # Return basic list without counts
                indexes = [{'name': idx, 'eventCount': 0} for idx in helper.get_indexes()]
            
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
