# Splunk AI Chatbot v2.0

An AI-powered chatbot **hosted entirely inside Splunk** that lets users ask
questions about their Splunk data in plain English.

| Feature | Detail |
|---|---|
| **LLM Backend** | Azure OpenAI (GPT-4o-mini) |
| **Search Engine** | Splunk's native search via REST API |
| **Interface** | Modern responsive UI with index selector |
| **Auth** | Splunk session token — no extra login required |
| **Proxy** | NTLM corporate proxy support (curl-based) |

---

## Architecture

```
Browser (Splunk Dashboard)
    │  HTTP POST (JSON)
    ▼
chatbot_handler.py   (Splunk REST handler)
    │
    ├─► azure_openai_client.py  ──► Azure OpenAI  (Turn 1 → generate SPL)
    │
    ├─► splunk_helper.py        ──► Splunk searchd (execute SPL)
    │
    └─► azure_openai_client.py  ──► Azure OpenAI  (Turn 2 → analyse results)
```

### Conversation loop
1. User types a question → **Azure OpenAI** decides if a Splunk search is needed.
2. If yes, the LLM emits a SPL query — the backend executes it against Splunk.
3. Search results are sent back to the LLM for natural-language summarisation.
4. The final answer (+ collapsible SPL + results table) appears in the chat UI.

---

## Installation

### 1 — Copy the app into Splunk

```powershell
# Windows
Copy-Item -Recurse .\splunk_chatbot "C:\Program Files\Splunk\etc\apps\"

# Linux / macOS
cp -r splunk_chatbot $SPLUNK_HOME/etc/apps/
```

### 2 — Install Python dependencies

The `openai` SDK is not bundled with Splunk. Install it into the app's `lib/`
folder so it is available to Splunk's Python interpreter:

```powershell
# Windows (from inside splunk_chatbot/)
.\install_packages.ps1
```

```bash
# Linux / macOS
chmod +x install_packages.sh && ./install_packages.sh
```

### 3 — Store the API key securely (recommended)

Never store API keys in plain-text config files in production.  
Use Splunk's encrypted credential store:

```bash
curl -k -u admin:YOUR_ADMIN_PASSWORD \
  https://localhost:8089/servicesNS/nobody/splunk_chatbot/storage/passwords \
  -d "name=azure_openai_api_key&password=ef6eec30532d48a7a512fb077b837246&realm=splunk_chatbot"
```

Or via Splunk Web → **Settings → Passwords**.

### 4 — (Optional) Override configuration

Create `local/chatbot_config.conf` to override defaults without modifying
the app's `default/` folder:

```ini
[azure_openai]
azure_endpoint   = https://aoai-farm.bosch-temp.com/api
azure_deployment = gpt-4o
api_version      = 2024-08-01-preview
max_tokens       = 2000
temperature      = 0.1
# Only set api_key here for local development — use credential store in production
# api_key = your-key-here

[splunk_search]
default_time_range = -24h
max_results        = 500
search_timeout     = 60
```

### 4a — Add BBM metric skills and query templates

You can now define metric-specific prompt rules and reusable SPL templates in:

```text
default/bbm_metric_skills.json
local/bbm_metric_skills.json
```

Each skill can define:

| Field | Purpose |
|---|---|
| `name` | Metric name, for example `BBM1` |
| `aliases` | User phrases that should activate the metric skill |
| `description` | What the metric means |
| `field_hints` | Preferred Splunk fields for that metric |
| `rules` | Query rules the assistant should follow |
| `placeholders` | Placeholder help text such as `{{index}}`, `{{project}}` |
| `query_templates` | Reusable SPL templates with placeholders |

Example:

```json
{
  "skills": [
    {
      "name": "BBM1",
      "aliases": ["bbm1", "bbm 1", "metric 1"],
      "description": "Business metric BBM1",
      "field_hints": ["Project", "MetricName", "MetricValue"],
      "rules": [
        "Use the selected index.",
        "Do not invent fields.",
        "Discover project values first if project is missing."
      ],
      "placeholders": {
        "index": "Selected Splunk index",
        "project": "Project name from the user request",
        "earliest": "Earliest time bound",
        "limit": "Maximum rows"
      },
      "query_templates": [
        "index={{index}} earliest={{earliest}} MetricName=\"BBM1\" | stats count avg(MetricValue) by Project | head {{limit}}",
        "index={{index}} earliest={{earliest}} Project=\"{{project}}\" MetricName=\"BBM1\" | table _time Project MetricValue | head {{limit}}"
      ]
    }
  ]
}
```

When the user asks about `BBM1`, `BBM2`, and so on, the assistant will inject the matching skill rules and templates into the system prompt before generating SPL.

### 5 — Restart Splunk

```bash
$SPLUNK_HOME/bin/splunk restart
```

### 6 — Open the chatbot

Navigate to:  
**`https://<splunk-host>:8000/en-US/app/splunk_chatbot/chatbot`**

---

## File Structure

```
splunk_chatbot/
├── default/
│   ├── app.conf                  ← App metadata
│   ├── restmap.conf              ← REST endpoint definitions
│   ├── chatbot_config.conf       ← Azure OpenAI & search settings
│   ├── collections.conf          ← KV Store schema (session history)
│   ├── transforms.conf           ← KV Store lookup definition
│   └── data/ui/
│       ├── nav/default.xml       ← Navigation bar
│       └── views/chatbot.xml     ← Dashboard (chat UI)
├── bin/
│   ├── chatbot_handler.py        ← REST handler (main entry point)
│   ├── azure_openai_client.py    ← LLM orchestration + SPL detection
│   └── splunk_helper.py          ← Splunk search & metadata utilities
├── appserver/static/
│   ├── css/chatbot.css           ← Dark-theme chat styling
│   └── js/chatbot.js             ← Frontend logic (RequireJS module)
├── lib/                          ← (created by install script) Python deps
├── metadata/default.meta         ← Permission defaults
├── requirements.txt
├── install_packages.ps1          ← Windows dep installer
└── install_packages.sh           ← Linux/macOS dep installer
```

---

## Usage examples

| Question | What happens |
|---|---|
| "Show top 10 errors in the last 24 hours" | SPL generated, search executed, results summarised |
| "How many events per sourcetype today?" | `stats count by sourcetype` query run |
| "Create a report of failed logins by user" | Multi-field aggregation + insight |
| "What is a Splunk lookup?" | Answered directly, no search needed |
| "Show HTTP 5xx errors over the last 6 hours as a time chart" | `timechart` SPL generated |

---

## Security notes

* API keys are retrieved from Splunk's **encrypted password store** — not from env vars or plain text.
* All chat requests require a valid **Splunk session token** (`requireAuthentication = true`).
* User input is length-limited (4 000 chars) and never passed to the OS shell.
* SPL queries are executed under the **caller's Splunk permissions** — no privilege escalation.
* Internal Splunk REST calls use `verify=False` for self-signed certs; replace with a proper CA bundle in production.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| 404 on `/services/chatbot/chat` | Restart Splunk after installing; check `restmap.conf` stanza names |
| `ImportError: No module named openai` | Run the `install_packages` script and restart |
| Empty responses from LLM | Check that the API key and endpoint are correct in `chatbot_config.conf` |
| Search returns 0 results | Verify the user has read access to the target index |
| `SSLError` on internal Splunk connection | Self-signed cert — `verify=False` is set by default in `splunk_helper.py` |
