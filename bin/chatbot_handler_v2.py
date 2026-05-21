"""
chatbot_handler.py
──────────────────
Enhanced Splunk REST handlers for the AI Chatbot app.
Provides chat, metadata, and analytics endpoints.

Registered endpoints (restmap.conf):
  POST /services/chatbot_chat      → ChatbotHandler
  GET  /services/chatbot_metadata  → MetadataHandler
"""

import sys
import os
import json
import logging

# ── Path bootstrap ──────────────────────────────────────────────────────────
APP_HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN_DIR  = os.path.join(APP_HOME, 'bin')

# IMPORTANT: Put Splunk's own site-packages FIRST so we use its built-in
# requests (2.32) rather than the incompatible compiled wheels in app lib/.
_SPLUNK_SITE = r'C:\Program Files\Splunk\Python-3.9\lib\site-packages'
_SPLUNK_LIB = r'C:\Program Files\Splunk\etc\apps\splunk_instrumentation\bin\splunk_instrumentation'

for _p in (_SPLUNK_SITE, _SPLUNK_LIB, BIN_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from splunk.persistconn.application import PersistentServerConnectionApplication

logger = logging.getLogger('splunk.chatbot')


# ── Helpers ──────────────────────────────────────────────────────────────────

def _load_conf(app_home: str, conf_filename: str, target_section: str) -> dict:
    """Parse a simple Splunk .conf file and return key/value pairs for one stanza."""
    conf_path = os.path.join(app_home, 'default', conf_filename)
    local_path = os.path.join(app_home, 'local', conf_filename)
    settings: dict = {}

    for path in (conf_path, local_path):
        if not os.path.isfile(path):
            continue
        current_section = None
        with open(path, 'r', encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if line.startswith('[') and line.endswith(']'):
                    current_section = line[1:-1]
                elif '=' in line and current_section == target_section:
                    key, _, value = line.partition('=')
                    value = value.strip()
                    if value:
                        settings[key.strip()] = value
    return settings


def _get_api_key(session_key: str, app_name: str, fallback: str = '') -> str:
    """Retrieve API key from Splunk's encrypted credential store."""
    try:
        import splunk.entity as entity
        entities = entity.getEntities(
            ['admin', 'passwords'],
            namespace=app_name,
            owner='nobody',
            sessionKey=session_key,
        )
        for _, cred in entities.items():
            if cred.get('username') == 'azure_openai_api_key':
                key = cred.get('clear_password', '').strip()
                if key:
                    return key
    except Exception as exc:
        logger.warning('Could not fetch API key from credential store: %s', exc)

    if fallback:
        return fallback

    return 'ef6eec30532d48a7a512fb077b837246'


def _json_response(status: int, payload: dict) -> dict:
    """Return response dict for PersistentServerConnectionApplication."""
    return {
        'status': status,
        'payload': json.dumps(payload, ensure_ascii=False),
        'headers': {'Content-Type': 'application/json'}
    }


def _get_session_key(request: dict) -> str:
    """Extract session key from request headers."""
    return request.get('session', {}).get('authtoken', '')


def _create_splunk_helper(session_key: str, cfg: dict = None):
    """Create SplunkHelper instance with appropriate configuration."""
    # Try v2 module first
    try:
        from splunk_helper_v2 import SplunkHelper
        search_cfg = cfg or {}
        return SplunkHelper(
            host='localhost',
            port=8089,
            username='admin',  # Will be overridden by session key
            password='',
            app='search',
            max_results=int(search_cfg.get('max_results', 1000)),
        )
    except ImportError:
        # Fall back to original module
        from splunk_helper import SplunkHelper
        return SplunkHelper(
            session_key=session_key,
            max_results=int((cfg or {}).get('max_results', 500)),
            search_timeout=int((cfg or {}).get('search_timeout', 60)),
        )


def _create_assistant(api_key: str, cfg: dict, splunk_helper):
    """Create AI Assistant instance."""
    # Try v2 module first
    try:
        from azure_openai_client_v2 import SplunkAIAssistant
        return SplunkAIAssistant(
            api_key=api_key,
            azure_endpoint=cfg.get('azure_endpoint', 'https://aoai-farm.bosch-temp.com/api'),
            azure_deployment=cfg.get('azure_deployment', 'askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18'),
            api_version=cfg.get('api_version', '2024-08-01-preview'),
            splunk_helper=splunk_helper,
            max_tokens=int(cfg.get('max_tokens', 2500)),
            temperature=float(cfg.get('temperature', 0.1)),
        )
    except ImportError:
        from azure_openai_client import SplunkAIAssistant
        return SplunkAIAssistant(
            api_key=api_key,
            azure_endpoint=cfg.get('azure_endpoint', 'https://aoai-farm.bosch-temp.com/api'),
            azure_deployment=cfg.get('azure_deployment', 'gpt-4o'),
            api_version=cfg.get('api_version', '2024-08-01-preview'),
            splunk_helper=splunk_helper,
            max_tokens=int(cfg.get('max_tokens', 2000)),
            temperature=float(cfg.get('temperature', 0.1)),
        )


# ── Main chatbot handler ─────────────────────────────────────────────────────

class ChatbotHandler(PersistentServerConnectionApplication):
    """
    POST /services/chatbot_chat
    
    Enhanced chat handler with multi-source data support.
    
    Request Body (JSON):
    {
        "message": "Show me failed logins in the last hour",
        "session_id": "optional-client-session-id",
        "conversation_history": [
            {"role": "user", "content": "..."},
            {"role": "assistant", "content": "..."}
        ]
    }

    Response (JSON):
    {
        "response": "Markdown text from the assistant",
        "spl_query": "index=... | stats ...",
        "search_results": {
            "success": true,
            "results": [...],
            "result_count": N,
            "total_event_count": M,
            "execution_time": 1.23
        },
        "has_data": true | false,
        "visualization_type": "bar" | "pie" | "timechart" | "table",
        "follow_up_queries": ["...", "..."],
        "session_id": "..."
    }
    """

    APP_NAME = 'splunk_chatbot'

    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        try:
            request = json.loads(in_string)
            method = request.get('method', 'GET')
            
            if method == 'POST':
                return self.handle_POST(request)
            else:
                return self.handle_GET(request)
        except Exception as exc:
            logger.exception('Error parsing request')
            return _json_response(500, {'error': str(exc)})

    def handle_POST(self, request):
        try:
            session_key = _get_session_key(request)
            
            # ── Parse request ────────────────────────────────────────────────
            raw = request.get('payload', '{}')
            payload = json.loads(raw) if raw.strip() else {}

            message = str(payload.get('message', '')).strip()
            session_id = str(payload.get('session_id', 'default'))
            history = payload.get('conversation_history', [])

            if not message:
                return _json_response(400, {'error': 'message cannot be empty'})

            if len(message) > 4000:
                return _json_response(400, {'error': 'message exceeds 4000 character limit'})

            if not isinstance(history, list):
                history = []

            history = history[-20:]

            # ── Load config ──────────────────────────────────────────────────
            cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'azure_openai')
            search_cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'splunk_search')

            api_key = _get_api_key(
                session_key,
                self.APP_NAME,
                fallback=cfg.get('api_key', ''),
            )

            # ── Initialize components ────────────────────────────────────────
            splunk_helper = _create_splunk_helper(session_key, search_cfg)
            assistant = _create_assistant(api_key, cfg, splunk_helper)

            # ── Process message ──────────────────────────────────────────────
            result = assistant.chat(message, history)
            result['session_id'] = session_id

            return _json_response(200, result)

        except json.JSONDecodeError as exc:
            logger.warning('Invalid JSON in request body: %s', exc)
            return _json_response(400, {'error': 'Invalid JSON in request body'})
        except Exception as exc:
            logger.exception('Unhandled error in ChatbotHandler')
            return _json_response(500, {'error': f'Internal server error: {exc}'})

    def handle_GET(self, request):
        """Return service info."""
        cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'azure_openai')
        return _json_response(200, {
            'service': 'splunk-ai-chatbot',
            'version': '2.0.0',
            'azure_endpoint': cfg.get('azure_endpoint', ''),
            'deployment': cfg.get('azure_deployment', ''),
            'features': [
                'multi_index_search',
                'smart_visualization',
                'follow_up_suggestions',
                'data_export'
            ]
        })


# ── Metadata handler ─────────────────────────────────────────────────────────

class MetadataHandler(PersistentServerConnectionApplication):
    """
    GET /services/chatbot_metadata
    
    Returns available indexes, sourcetypes, and other metadata.
    """

    APP_NAME = 'splunk_chatbot'

    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        try:
            request = json.loads(in_string)
            session_key = _get_session_key(request)
            
            search_cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'splunk_search')
            splunk_helper = _create_splunk_helper(session_key, search_cfg)

            # Gather metadata
            metadata = {
                'indexes': [],
                'sourcetypes': [],
                'suggested_queries': []
            }

            try:
                if hasattr(splunk_helper, 'get_indexes'):
                    metadata['indexes'] = splunk_helper.get_indexes()
            except Exception as e:
                logger.warning('Failed to get indexes: %s', e)

            try:
                if hasattr(splunk_helper, 'get_sourcetypes'):
                    metadata['sourcetypes'] = splunk_helper.get_sourcetypes()
            except Exception as e:
                logger.warning('Failed to get sourcetypes: %s', e)

            try:
                if hasattr(splunk_helper, 'get_suggested_queries'):
                    metadata['suggested_queries'] = splunk_helper.get_suggested_queries()
            except Exception as e:
                logger.warning('Failed to get suggestions: %s', e)

            return _json_response(200, metadata)

        except Exception as exc:
            logger.exception('Error in MetadataHandler')
            return _json_response(500, {'error': str(exc)})
