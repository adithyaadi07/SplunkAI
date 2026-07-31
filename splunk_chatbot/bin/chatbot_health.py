"""
chatbot_health.py
─────────────────
Simple health check endpoint for the Splunk AI Chatbot.
"""

import json
from splunk.persistconn.application import PersistentServerConnectionApplication


class HealthHandler(PersistentServerConnectionApplication):
    """GET /services/chatbot_health — lightweight liveness check."""

    def __init__(self, command_line, command_arg):
        super().__init__()

    def handle(self, in_string):
        return {
            'status': 200,
            'payload': json.dumps({'status': 'ok', 'app': 'splunk_chatbot'}),
            'headers': {'Content-Type': 'application/json'}
        }
