# SPLUNKAI – File Intelligence Web App

A Flask-based web application that lets you upload any document and ask natural-language questions about its contents, powered by **Azure OpenAI GPT-4o** through the Bosch LLM Farm.

---

## Features

- Upload files in **14+ formats** — PDF, Word, PowerPoint, Excel, CSV, TXT, JSON, Markdown, logs, Python, XML, YAML
- Ask unlimited questions in a **ChatGPT-style chat interface**
- Answers are grounded in the uploaded file content only
- All processing is **in-memory** — no files are written to disk
- Works behind the **Bosch corporate proxy** (SSL inspection handled automatically)

---

## Project Structure

```
splunkai/
│
├── app.py               # Main Flask app — routes, file extraction, LLM call
├── basicai.py           # Original standalone Azure OpenAI CLI script
├── llmconnect.py        # Azure OpenAI + Phoenix tracing CLI script
├── modelselector.py     # Multi-model selector CLI script
├── README.md            # This file
│
└── templates/
    └── index.html       # Single-page UI (sidebar + chat interface)
```

---

## Approach

### 1. File Upload (in-memory)
When a user uploads a file via the sidebar:
- The raw bytes are read into memory (never saved to disk)
- A format-specific extractor converts the bytes to plain text
- The extracted text is stored in a **server-side Python dict** keyed by a UUID session ID (stored in the browser cookie)
- A maximum of **20,000 characters** is kept to stay within LLM context limits (configurable via `SPLUNKAI_MAX_FILE_CHARS`)

### 2. Text Extraction per Format

| Format | Library used |
|---|---|
| PDF | `pdfplumber` — extracts text page by page |
| Word (.docx) | `python-docx` — iterates paragraphs |
| PowerPoint (.pptx) | `python-pptx` — iterates slides and shapes |
| Excel (.xlsx) | `openpyxl` — reads all sheets and cells |
| CSV | Built-in `csv` module |
| TXT / MD / JSON / YAML / LOG / PY / XML | Plain UTF-8 / Latin-1 decode |

### 3. Question Answering
When the user submits a question:
- A prompt is built that embeds the full extracted file text as context
- The prompt instructs the LLM to answer **only from the file content**
- The prompt + question is sent to Azure OpenAI GPT-4o via `chat.completions.create`
- The answer is returned via JSON and rendered as a chat bubble — **no page reload**

### 4. Corporate Proxy Handling
The Bosch network routes HTTPS traffic through a local proxy at `127.0.0.1:8080` with SSL inspection. The standard `httpx` client (used by the `openai` SDK) fails because it cannot verify the proxy's self-signed certificate.

**Fix:** A custom `httpx.Client` is created with:
- `transport=httpx.HTTPTransport(proxy="http://127.0.0.1:8080", verify=False)`
- This client is passed directly to the `AzureOpenAI(http_client=...)` constructor

### 5. Session Management
- Each browser tab gets a unique session ID (UUID) stored in a Flask cookie
- The server-side `_store` dict maps `session_id → { filename, content, messages }`
- `POST /reset` clears the store entry and the cookie session
- Data is lost on server restart (suitable for demo/dev use)

---

## Requirements

### Python Version
Python **3.9+** (tested on 3.11 in the `azure-openai-learn` conda environment)

### Python Packages

Install all dependencies with:

```bash
pip install flask openai httpx pdfplumber python-docx python-pptx openpyxl
```

| Package | Purpose |
|---|---|
| `flask` | Web framework |
| `openai` | Azure OpenAI Python SDK |
| `httpx` | HTTP client used by the openai SDK (custom proxy config) |
| `pdfplumber` | PDF text extraction |
| `python-docx` | Word document text extraction |
| `python-pptx` | PowerPoint text extraction |
| `openpyxl` | Excel text extraction |
| `werkzeug` | Secure filename handling (installed with Flask) |

---

## Configuration

All settings can be overridden via **environment variables**:

| Variable | Default | Description |
|---|---|---|
| `AZURE_OPENAI_API_KEY` | `ef6eec30...` | Your Azure OpenAI subscription key |
| `AZURE_OPENAI_ENDPOINT` | `https://aoai-farm.bosch-temp.com/api` | Azure OpenAI endpoint |
| `AZURE_OPENAI_DEPLOYMENT` | `askbosch-prod-farm-openai-gpt-4o-2024-05-13` | Deployment name |
| `AZURE_OPENAI_MODEL` | `openai-gpt-4o-2024-05-13` | Model name |
| `AZURE_OPENAI_API_VERSION` | `2024-02-15-preview` | API version |
| `HTTPS_PROXY` | `http://127.0.0.1:8080` | Corporate proxy URL |
| `FLASK_SECRET_KEY` | `dev-secret-key-change-me` | Flask session signing key |
| `FLASK_RUN_HOST` | `127.0.0.1` | Host to bind the server |
| `FLASK_RUN_PORT` | `5000` | Port to bind the server |
| `FLASK_DEBUG` | `1` | Enable Flask debug mode (`0` to disable) |
| `SPLUNKAI_MAX_FILE_CHARS` | `20000` | Max characters from file sent to LLM |

---

## How to Run

```bash
# 1. Activate your conda environment
conda activate azure-openai-learn

# 2. Install dependencies (first time only)
pip install flask openai httpx pdfplumber python-docx python-pptx openpyxl

# 3. Start the server
cd C:\Users\DTQ2KOR\Documents\splunkai
python app.py

# 4. Open in browser
# http://127.0.0.1:5000
```

---

## How to Use

1. **Upload a file** — drag and drop or click the upload area in the left sidebar
2. **Wait for confirmation** — the filename appears with a ✓ Ready badge
3. **Ask a question** — type in the input bar at the bottom and press Enter
4. **Read the answer** — appears as a chat bubble in the main area
5. **Ask more questions** — the full file context is reused for every question
6. **Clear session** — click "Clear session" to remove the file and start fresh

---

## API Endpoints

| Method | Route | Description |
|---|---|---|
| `GET` | `/` | Render the main UI |
| `POST` | `/upload` | Upload a file (multipart/form-data), returns JSON |
| `POST` | `/ask` | Ask a question (JSON body `{"question": "..."`}), returns JSON |
| `POST` | `/reset` | Clear session data, returns JSON |
