# Splunk AI Chatbot

An AI-powered chatbot for Splunk that uses Azure OpenAI to generate SPL queries and analyze data from natural language questions.

## Features

- 🤖 **Natural Language to SPL** - Ask questions in plain English, get SPL queries automatically
- � **Multi-source Search** - Search across multiple indexes and sourcetypes
- 📊 **Dynamic Field Discovery** - Automatically discovers fields in your selected index
- 📈 **Visualization Suggestions** - Auto-recommends chart types based on query results
- 💬 **Conversation History** - Maintains context across multiple questions

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Splunk Web    │────▶│  REST Handler    │────▶│  Azure OpenAI   │
│   (Chatbot UI)  │     │  (chatbot_handler)│     │  (GPT-4o-mini)  │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                               │
                               ▼
                        ┌──────────────────┐
                        │  Splunk Search   │
                        │  (splunk_helper) │
                        └──────────────────┘
```

## Installation

### Prerequisites

- Splunk Enterprise 8.x or 9.x
- Python 3.9+ (included with Splunk)
- Azure OpenAI API access

### Step 1: Copy App to Splunk

```powershell
# Copy the entire folder to Splunk apps directory
Copy-Item -Recurse "splunk_chatbot_github" "C:\Program Files\Splunk\etc\apps\splunk_chatbot"
```

Or on Linux:
```bash
cp -r splunk_chatbot_github $SPLUNK_HOME/etc/apps/splunk_chatbot
```

### Step 2: Configure Azure OpenAI

Edit `default/chatbot_config.conf`:

```ini
[azure_openai]
azure_endpoint   = https://your-endpoint.openai.azure.com/api
azure_deployment = your-deployment-name
api_version      = 2024-08-01-preview
```

### Step 3: Store API Key Securely

```bash
# Use Splunk's credential store (recommended)
curl -k -u admin:password https://localhost:8089/servicesNS/nobody/splunk_chatbot/storage/passwords \
     -d "name=azure_openai_api_key&password=YOUR_API_KEY&realm=splunk_chatbot"
```

### Step 4: Restart Splunk

```powershell
& "C:\Program Files\Splunk\bin\splunk.exe" restart
```

## Usage

1. Open Splunk Web: `http://localhost:8000`
2. Navigate to **Splunk Chatbot** app
3. Click on **Chatbot** in the navigation
4. Start asking questions!

### Example Prompts

```
Show me recent events in this index
What sourcetypes are available?
Count events by status
Show me errors from the last hour
What are the top hosts by event count?
```

## File Structure

```
splunk_chatbot/
├── bin/                          # Python handlers and scripts
│   ├── chatbot_handler.py        # Main REST handler
│   ├── azure_openai_client.py    # Azure OpenAI integration
│   ├── splunk_helper.py          # Splunk search helper
│   └── chatbot_indexes.py        # Index discovery endpoint
├── default/                      # Default Splunk configs
│   ├── app.conf                  # App metadata
│   ├── chatbot_config.conf       # Chatbot settings
│   ├── restmap.conf              # REST endpoint definitions
│   └── data/ui/views/            # Dashboard XMLs
├── local/                        # Local overrides
│   ├── indexes.conf              # Custom indexes
│   ├── inputs.conf               # Data inputs
│   └── props.conf                # Field extractions
├── appserver/static/             # Frontend assets
│   ├── chatbot.html              # Chatbot UI
│   ├── css/chatbot.css           # Styles
│   └── js/chatbot.js             # JavaScript
├── lookups/                      # Lookup tables
└── metadata/                     # Permissions
```

## Configuration

### chatbot_config.conf

| Setting | Description | Default |
|---------|-------------|---------|
| `azure_endpoint` | Azure OpenAI endpoint URL | - |
| `azure_deployment` | Model deployment name | gpt-4o-mini |
| `api_version` | API version | 2024-08-01-preview |
| `max_tokens` | Max response tokens | 2500 |
| `temperature` | Response creativity (0-1) | 0.1 |

### splunk_search settings

| Setting | Description | Default |
|---------|-------------|---------|
| `default_time_range` | Default search time | 0 (all time) |
| `max_results` | Max rows returned | 1000 |
| `search_timeout` | Search timeout (seconds) | 120 |

## Troubleshooting

### No data returned

1. Verify data is indexed:
```spl
index=* earliest=-24h | stats count by index, sourcetype
```

2. Check the time range matches when your data was indexed

### API errors

1. Check API key is stored correctly
2. Verify network/proxy settings
3. Check Splunk logs: `index=_internal sourcetype=splunkd chatbot`

### Permission errors

1. Ensure user has `admin` or `power` role
2. Check `metadata/default.meta` permissions

## License

MIT License - See LICENSE file

## Contributing

1. Fork the repository
2. Create a feature branch
3. Submit a pull request

## Support

For issues, please open a GitHub issue with:
- Splunk version
- Error message/logs
- Steps to reproduce
