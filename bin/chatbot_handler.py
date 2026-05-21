"""
chatbot_handler.py
──────────────────
Splunk REST handlers for the AI Chatbot app using PersistentServerConnectionApplication.

Registered endpoints (restmap.conf):
  POST /services/chatbot/chat    → ChatbotHandler
  GET  /services/chatbot/health  → HealthHandler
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
for _p in (_SPLUNK_SITE, BIN_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)
# Do NOT add lib/ to sys.path — it contains pydantic-core/jiter wheels
# compiled for Python 3.12 which crash on Splunk's Python 3.9.

from splunk.persistconn.application import PersistentServerConnectionApplication

logger = logging.getLogger('splunk.chatbot')


# ── Helpers ──────────────────────────────────────────────────────────────────

def _load_conf(app_home: str, conf_filename: str, target_section: str) -> dict:
    """Parse a simple Splunk .conf file and return key/value pairs for one stanza."""
    conf_path = os.path.join(app_home, 'default', conf_filename)
    local_path = os.path.join(app_home, 'local', conf_filename)
    settings: dict = {}

    for path in (conf_path, local_path):          # local overrides default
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
                    if value:                        # skip empty values
                        settings[key.strip()] = value
    return settings


def _get_api_key(session_key: str, app_name: str, fallback: str = '') -> str:
    """
    Retrieve the Azure OpenAI API key from Splunk's encrypted credential store.
    Falls back to a plain-text value only in development / if nothing is stored.
    """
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

    # Fallback: plain-text value from chatbot_config.conf (dev use only)
    if fallback:
        return fallback

    # Hard-coded development default — replace before production deployment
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


# ── Main chatbot handler ─────────────────────────────────────────────────────

class ChatbotHandler(PersistentServerConnectionApplication):
    """
    POST /services/chatbot/chat
    Body (JSON):
      {
        "message": "Show me failed logins in the last hour",
        "session_id": "optional-client-session-id",
        "conversation_history": [    // optional prior turns
          {"role": "user",      "content": "..."},
          {"role": "assistant", "content": "..."}
        ]
      }

    Response (JSON):
      {
        "response":       "Markdown text from the assistant",
        "spl_query":      "index=... | stats ...",   // or null
        "search_results": { "success": true, "results": [...], "result_count": N },
        "has_data":       true | false,
        "session_id":     "..."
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
            selected_index = str(payload.get('selected_index', '')).strip() or None

            if not message:
                return _json_response(400, {'error': 'message cannot be empty'})

            # Basic input sanitisation — guard against excessively large payloads
            if len(message) > 4000:
                return _json_response(400, {'error': 'message exceeds 4000 character limit'})

            if not isinstance(history, list):
                history = []

            # Keep at most the last 20 turns (10 exchanges) to stay within token limits
            history = history[-20:]

            # ── Load config ──────────────────────────────────────────────────
            cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'azure_openai')
            search_cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'splunk_search')

            # API key precedence: credential store → local conf → hard-coded dev value
            api_key = _get_api_key(
                session_key,
                self.APP_NAME,
                fallback=cfg.get('api_key', ''),
            )

            # ── Import local modules ─────────────────────────────────────────
            from azure_openai_client import SplunkAIAssistant
            from splunk_helper import SplunkHelper

            splunk_helper = SplunkHelper(
                session_key=session_key,
                max_results=int(search_cfg.get('max_results', 500)),
                search_timeout=int(search_cfg.get('search_timeout', 60)),
            )

            assistant = SplunkAIAssistant(
                api_key=api_key,
                azure_endpoint=cfg.get('azure_endpoint', 'https://aoai-farm.bosch-temp.com/api'),
                azure_deployment=cfg.get('azure_deployment', 'gpt-4o'),
                api_version=cfg.get('api_version', '2024-08-01-preview'),
                splunk_helper=splunk_helper,
                max_tokens=int(cfg.get('max_tokens', 2000)),
                temperature=float(cfg.get('temperature', 0.1)),
            )

            # ── Process message ──────────────────────────────────────────────
            result = assistant.chat(message, history, selected_index=selected_index)
            result['session_id'] = session_id
            result['selected_index'] = selected_index

            return _json_response(200, result)

        except json.JSONDecodeError as exc:
            logger.warning('Invalid JSON in request body: %s', exc)
            return _json_response(400, {'error': 'Invalid JSON in request body'})
        except Exception as exc:
            logger.exception('Unhandled error in ChatbotHandler')
            return _json_response(500, {'error': f'Internal server error: {exc}'})

    def handle_GET(self, request):
        """Return basic info — useful for client-side config discovery."""
        cfg = _load_conf(APP_HOME, 'chatbot_config.conf', 'azure_openai')
        return _json_response(200, {
            'service': 'splunk-ai-chatbot',
            'azure_deployment': cfg.get('azure_deployment', 'gpt-4o'),
            'azure_endpoint':   cfg.get('azure_endpoint', ''),
            'api_version':      cfg.get('api_version', ''),
        })
