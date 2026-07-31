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
        # Handle both dict and list formats
        if isinstance(entities, dict):
            for _, cred in entities.items():
                if isinstance(cred, dict) and cred.get('username') == 'azure_openai_api_key':
                    key = cred.get('clear_password', '').strip()
                    if key:
                        return key
        elif isinstance(entities, (list, tuple)):
            for cred in entities:
                if isinstance(cred, dict) and cred.get('username') == 'azure_openai_api_key':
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
            
            # ── Debug: log full request structure ────────────────────────────
            logger.info('Request keys: %s', list(request.keys()) if isinstance(request, dict) else type(request))
            
            # ── Parse request ────────────────────────────────────────────────
            # Splunk REST can pass data in multiple ways:
            # 1. JSON body via 'payload' key
            # 2. Form data via 'form' key
            # 3. Query params
            
            payload = {}
            raw = request.get('payload', '') if isinstance(request, dict) else ''
            form = request.get('form', {}) if isinstance(request, dict) else {}
            
            logger.info('raw type=%s, form type=%s', type(raw).__name__, type(form).__name__)
            
            # Try JSON payload first
            if raw and isinstance(raw, str) and raw.strip():
                try:
                    payload = json.loads(raw)
                except json.JSONDecodeError:
                    logger.warning('Could not parse payload as JSON, trying form data')
            
            # Fall back to form data
            if not payload and form:
                if isinstance(form, dict):
                    # Form data comes as lists, take first element
                    payload = {k: v[0] if isinstance(v, list) and v else v for k, v in form.items()}
                elif isinstance(form, list):
                    # Handle if form is a list of tuples/dicts
                    for item in form:
                        if isinstance(item, dict):
                            for k, v in item.items():
                                payload[k] = v[0] if isinstance(v, list) and v else v
                        elif isinstance(item, (list, tuple)) and len(item) >= 2:
                            payload[item[0]] = item[1]
            
            # Also check query params
            if not payload:
                query = request.get('query', {}) if isinstance(request, dict) else {}
                if query and isinstance(query, dict):
                    payload = {k: v[0] if isinstance(v, list) and v else v for k, v in query.items()}
            
            logger.info('Parsed payload keys: %s', list(payload.keys()) if isinstance(payload, dict) else 'not a dict')

            message = str(payload.get('message', '')).strip()
            session_id = str(payload.get('session_id', 'default'))
            history = payload.get('conversation_history', [])
            selected_index = str(payload.get('selected_index', '')).strip() or None
            
            # Handle conversation_history as JSON string (from form data)
            if isinstance(history, str):
                try:
                    history = json.loads(history)
                except json.JSONDecodeError:
                    history = []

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
            
            # Debug: log loaded config
            logger.info('Loaded config: proxy_user=%r, proxy_host=%r, proxy_port=%r', 
                       cfg.get('proxy_user'), cfg.get('proxy_host'), cfg.get('proxy_port'))

            # API key precedence: credential store → local conf → hard-coded dev value
            api_key = _get_api_key(
                session_key,
                self.APP_NAME,
                fallback=cfg.get('api_key', ''),
            )

            # ── Import local modules ─────────────────────────────────────────
            try:
                from azure_openai_client import SplunkAIAssistant
                from splunk_helper import SplunkHelper
            except Exception as import_err:
                logger.exception('Failed to import modules')
                return _json_response(500, {'error': f'Import error: {import_err}'})
            
            try:
                splunk_helper = SplunkHelper(
                    session_key=session_key,
                    max_results=int(search_cfg.get('max_results', 500) if isinstance(search_cfg, dict) else 500),
                    search_timeout=int(search_cfg.get('search_timeout', 60) if isinstance(search_cfg, dict) else 60),
                )
            except Exception as splunk_err:
                logger.exception('Failed to create SplunkHelper')
                return _json_response(500, {'error': f'SplunkHelper error: {splunk_err}'})

            try:
                assistant = SplunkAIAssistant(
                    api_key=api_key,
                    azure_endpoint=cfg.get('azure_endpoint', 'https://aoai-farm.bosch-temp.com/api') if isinstance(cfg, dict) else 'https://aoai-farm.bosch-temp.com/api',
                    azure_deployment=cfg.get('azure_deployment', 'askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18') if isinstance(cfg, dict) else 'askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18',
                    api_version=cfg.get('api_version', '2024-08-01-preview') if isinstance(cfg, dict) else '2024-08-01-preview',
                    splunk_helper=splunk_helper,
                    max_tokens=int(cfg.get('max_tokens', 2000) if isinstance(cfg, dict) else 2000),
                    temperature=float(cfg.get('temperature', 0.1) if isinstance(cfg, dict) else 0.1),
                    proxy_host=cfg.get('proxy_host', 'rb-proxy-de.bosch.com') if isinstance(cfg, dict) else 'rb-proxy-de.bosch.com',
                    proxy_port=cfg.get('proxy_port', '8080') if isinstance(cfg, dict) else '8080',
                    proxy_user=cfg.get('proxy_user', '') if isinstance(cfg, dict) else '',
                    proxy_password=cfg.get('proxy_password', '') if isinstance(cfg, dict) else '',
                )
            except Exception as assistant_err:
                logger.exception('Failed to create SplunkAIAssistant')
                return _json_response(500, {'error': f'Assistant init error: {assistant_err}'})

            # ── Process message ──────────────────────────────────────────────
            try:
                result = assistant.chat(message, history, selected_index=selected_index)
                result['session_id'] = session_id
                result['selected_index'] = selected_index
                return _json_response(200, result)
            except Exception as chat_err:
                logger.exception('Error in assistant.chat()')
                return _json_response(500, {'error': f'Chat error: {chat_err}'})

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
