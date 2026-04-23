from flask import Flask, render_template, request, session, jsonify
from werkzeug.utils import secure_filename
import os
import uuid
import io
import csv
import httpx

import pdfplumber
from docx import Document as DocxDocument
from pptx import Presentation
import openpyxl

from openai import AzureOpenAI

# ── Azure OpenAI config ───────────────────────────────────────────────────────
_API_KEY    = os.getenv("AZURE_OPENAI_API_KEY", "b31b5d5abfe940639eb42f9d8a1344da")
_ENDPOINT   = os.getenv("AZURE_OPENAI_ENDPOINT", "https://aoai-farm.bosch-temp.com/api")
_API_VER    = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")
_DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18")
_MODEL      = _DEPLOYMENT

# Corporate proxy does SSL inspection — must pass verify=False and explicit proxy
_proxy_url = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or "http://127.0.0.1:8080"
_http_client = httpx.Client(
    transport=httpx.HTTPTransport(proxy=_proxy_url, verify=False),
    verify=False,
)

_azure_client = AzureOpenAI(
    api_key=_API_KEY,
    azure_endpoint=_ENDPOINT,
    azure_deployment=_DEPLOYMENT,
    api_version=_API_VER,
    http_client=_http_client,
    default_headers={"genaiplatform-farm-subscription-key": _API_KEY},
)


def call_llm(prompt: str) -> str:
    """Send a prompt to Azure OpenAI via the corporate proxy."""
    response = _azure_client.chat.completions.create(
        model=_MODEL,
        messages=[{"role": "user", "content": [{"type": "text", "text": prompt}]}],
    )
    return response.choices[0].message.content

# ─────────────────────────────────────────────────────────────────────────────

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET_KEY", "dev-secret-key-change-me")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

ALLOWED_EXTENSIONS = {
    "txt", "md", "log", "csv", "json", "py", "xml", "yaml", "yml",
    "pdf", "docx", "doc", "pptx", "ppt", "xlsx", "xls",
}

# In-memory store keyed by session ID (suitable for single-user / demo use)
_store: dict = {}


def extract_text(raw_bytes: bytes, filename: str) -> str:
    """Extract plain text from various file formats."""
    ext = filename.rsplit(".", 1)[-1].lower()

    # ── PDF ──────────────────────────────────────
    if ext == "pdf":
        pages = []
        with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    pages.append(text)
        return "\n\n".join(pages) or "[No extractable text found in PDF]"

    # ── Word (.docx) ─────────────────────────────
    if ext in {"docx", "doc"}:
        doc = DocxDocument(io.BytesIO(raw_bytes))
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())

    # ── PowerPoint (.pptx) ───────────────────────
    if ext in {"pptx", "ppt"}:
        prs = Presentation(io.BytesIO(raw_bytes))
        lines = []
        for i, slide in enumerate(prs.slides, 1):
            lines.append(f"--- Slide {i} ---")
            for shape in slide.shapes:
                if hasattr(shape, "text") and shape.text.strip():
                    lines.append(shape.text)
        return "\n".join(lines)

    # ── Excel (.xlsx / .xls) ─────────────────────
    if ext in {"xlsx", "xls"}:
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        lines = []
        for sheet in wb.worksheets:
            lines.append(f"--- Sheet: {sheet.title} ---")
            for row in sheet.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                lines.append("\t".join(cells))
        return "\n".join(lines)

    # ── CSV ──────────────────────────────────────
    if ext == "csv":
        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError:
            text = raw_bytes.decode("latin-1", errors="ignore")
        reader = csv.reader(io.StringIO(text))
        return "\n".join(",".join(row) for row in reader)

    # ── Plain text fallback ───────────────────────
    try:
        return raw_bytes.decode("utf-8")
    except UnicodeDecodeError:
        return raw_bytes.decode("latin-1", errors="ignore")


def get_sid() -> str:
    if "sid" not in session:
        session["sid"] = str(uuid.uuid4())
    return session["sid"]


def get_store() -> dict:
    sid = get_sid()
    if sid not in _store:
        _store[sid] = {"messages": [], "filename": None, "content": None}
    return _store[sid]


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    store = get_store()
    return render_template(
        "index.html",
        filename=store["filename"],
        messages=store["messages"],
    )


@app.route("/upload", methods=["POST"])
def upload():
    store = get_store()

    if "file" not in request.files:
        return jsonify({"error": "No file part in request."}), 400

    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "No file selected."}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": f"File type not allowed. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}"}), 400

    filename = secure_filename(file.filename)
    raw_bytes = file.read()

    try:
        content = extract_text(raw_bytes, filename)
    except Exception as exc:
        return jsonify({"error": f"Could not extract text from file: {exc}"}), 400

    max_chars = int(os.getenv("SPLUNKAI_MAX_FILE_CHARS", "20000"))
    store["filename"] = filename
    store["content"] = content[:max_chars]

    return jsonify({"success": True, "filename": filename})


@app.route("/ask", methods=["POST"])
def ask():
    store = get_store()
    data = request.get_json() or {}
    question = data.get("question", "").strip()

    if not question:
        return jsonify({"error": "Please enter a question."}), 400

    file_content = store.get("content")
    filename = store.get("filename")

    if not file_content:
        return jsonify({"error": "Please upload a file first."}), 400

    prompt = (
        f"You are a helpful assistant analysing a file named '{filename}'.\n"
        "Use ONLY the following file content as your primary source of truth.\n"
        "If the answer is not clearly stated in the content, say you are not sure.\n\n"
        "--- File Content Start ---\n"
        f"{file_content}\n"
        "--- File Content End ---\n\n"
        f"Question: {question}\n"
        "Answer clearly and concisely."
    )

    try:
        answer = call_llm(prompt)
    except Exception as exc:
        import traceback
        err_detail = traceback.format_exc()
        print("[LLM ERROR]\n", err_detail)
        return jsonify({"error": f"LLM error: {exc}"}), 500

    store["messages"].append({"role": "user", "content": question})
    store["messages"].append({"role": "assistant", "content": answer})

    return jsonify({"answer": answer})


@app.route("/reset", methods=["POST"])
def reset():
    sid = get_sid()
    _store[sid] = {"messages": [], "filename": None, "content": None}
    return jsonify({"success": True})


if __name__ == "__main__":
    host = os.getenv("FLASK_RUN_HOST", "127.0.0.1")
    port = int(os.getenv("FLASK_RUN_PORT", "5000"))
    debug = os.getenv("FLASK_DEBUG", "1") == "1"
    app.run(host=host, port=port, debug=debug)
