"""
chatbot_controller.py  (appserver/controllers/chatbot.py)
----------------------------------------------------------
CherryPy controller for the Splunk AI Chatbot app.

Accessible via Splunk Web (port 8000) at:
  GET  /en-US/custom/splunk_chatbot/chatbot/health
  POST /en-US/custom/splunk_chatbot/chatbot/chat

This is the correct way to expose REST endpoints through Splunk Web
in Splunk 8+ / 10.x — no restmap.conf needed for port-8000 access.
"""

import os
import sys
import json
import logging

import cherrypy

import splunk.appserver.mrsparkle.controllers as controllers
from splunk.appserver.mrsparkle.lib.decorators import expose_page

logger = logging.getLogger('splunk.app.chatbot')

# ── Path bootstrap ────────────────────────────────────────────────────────────
APP_HOME = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIB_DIR  = os.path.join(APP_HOME, 'lib')
BIN_DIR  = os.path.join(APP_HOME, 'bin')
for _p in (LIB_DIR, BIN_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_conf(conf_filename, target_section):
    """Read key=value pairs from a .conf file section (local overrides default)."""
    settings = {}
    for subdir in ('default', 'local'):
        path = os.path.join(APP_HOME, subdir, conf_filename)
        if not os.path.isfile(path):
            continue
        current = None
        with open(path, 'r', encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                if line.startswith('[') and line.endswith(']'):
                    current = line[1:-1]
                elif '=' in line and current == target_section:
                    k, _, v = line.partition('=')
                    v = v.strip()
                    if v:
                        settings[k.strip()] = v
    return settings


class Chatbot(controllers.BaseController):
    """
    CherryPy controller mapped to /en-US/custom/splunk_chatbot/chatbot/<method>
    """

    def _json(self, data, status=200):
        """Return a JSON-encoded byte response with correct Content-Type."""
        cherrypy.response.status = status
        cherrypy.response.headers['Content-Type'] = 'application/json; charset=utf-8'
        body = json.dumps(data, ensure_ascii=False)
        return body.encode('utf-8')

    # ── GET /health ───────────────────────────────────────────────────────────
    @expose_page(must_login=True, methods=['GET'])
    def health(self, **kwargs):
        try:
            return self._json({'status': 'ok', 'app': 'splunk_chatbot'})
        except Exception as exc:
            logger.exception('health endpoint error')
            return self._json({'status': 'error', 'error': str(exc)}, 500)

    # ── POST /chat ────────────────────────────────────────────────────────────
    @expose_page(must_login=True, methods=['POST'])
    def chat(self, **kwargs):
        try:
            # ── Parse request body ────────────────────────────────────────────
            cl  = int(cherrypy.request.headers.get('Content-Length', 0))
            raw = cherrypy.request.body.read(cl) if cl else b'{}'
            if isinstance(raw, bytes):
                raw = raw.decode('utf-8')
            payload = json.loads(raw) if raw.strip() else {}

            message    = str(payload.get('message', '')).strip()
            session_id = str(payload.get('session_id', 'default'))
            history    = payload.get('conversation_history', [])

            if not message:
                return self._json({'error': 'message cannot be empty'}, 400)
            if len(message) > 4000:
                return self._json({'error': 'message exceeds 4000 character limit'}, 400)
            if not isinstance(history, list):
                history = []
            history = history[-20:]

            # ── Load config ───────────────────────────────────────────────────
            cfg        = _load_conf('chatbot_config.conf', 'azure_openai')
            search_cfg = _load_conf('chatbot_config.conf', 'splunk_search')
            api_key    = cfg.get('api_key', '')

            # ── Get Splunk session key ────────────────────────────────────────
            try:
                session_key = self.get_session_key()
            except Exception:
                session_key = cherrypy.session.get('sessionKey', '')

            # ── Import app modules (lazy, so import errors surface cleanly) ───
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
                azure_deployment=cfg.get('azure_deployment', 'askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18'),
                api_version=cfg.get('api_version', '2024-08-01-preview'),
                splunk_helper=splunk_helper,
                max_tokens=int(cfg.get('max_tokens', 2000)),
                temperature=float(cfg.get('temperature', 0.1)),
                proxy_host=cfg.get('proxy_host', 'rb-proxy-de.bosch.com'),
                proxy_port=cfg.get('proxy_port', '8080'),
                proxy_user=cfg.get('proxy_user', ''),
                proxy_password=cfg.get('proxy_password', ''),
            )

            result = assistant.chat(message, history)
            result['session_id'] = session_id
            return self._json(result)

        except Exception as exc:
            logger.exception('chat endpoint error')
            import traceback
            return self._json({
                'error': str(exc),
                'trace': traceback.format_exc()
            }, 500)
