import os
from openai import AzureOpenAI
from phoenix.otel import register
from opentelemetry import trace

# -------------------------------------------------------
# 1. Configure Phoenix OpenTelemetry Exporter
# -------------------------------------------------------

# Ensure local OTLP traffic bypasses corporate HTTP(S) proxies so that
# communication with a locally running Phoenix collector works reliably.
no_proxy_hosts = "127.0.0.1,localhost"
existing_no_proxy = os.environ.get("NO_PROXY") or os.environ.get("no_proxy")
if existing_no_proxy:
    if no_proxy_hosts not in existing_no_proxy:
        updated_no_proxy = f"{existing_no_proxy},{no_proxy_hosts}"
    else:
        updated_no_proxy = existing_no_proxy
else:
    updated_no_proxy = no_proxy_hosts

os.environ["NO_PROXY"] = updated_no_proxy
os.environ["no_proxy"] = updated_no_proxy

# Phoenix configuration: adjust the endpoint only if you run the Phoenix
# server locally. The default learn setup uses localhost.
os.environ["PHOENIX_COLLECTOR_ENDPOINT"] = "http://127.0.0.1:6006"
os.environ["PHOENIX_PROJECT_NAME"] = "azure-openai-demo"

# Start Phoenix OTEL exporter (auto instrumentation ON). If the collector
# is not reachable, fall back gracefully so the script still runs.
try:
    tracer_provider = register(
        project_name="azure-openai-demo",
        auto_instrument=True,
    )
    tracer = trace.get_tracer("azure-openai-tracer")
except Exception as exc:  # pragma: no cover - defensive
    print("Phoenix tracing is disabled (failed to initialize):", exc)
    tracer = trace.get_tracer("azure-openai-tracer")
 
 
# -------------------------------------------------------
# 2. Azure OpenAI Client Setup (YOUR CODE STYLE)
# -------------------------------------------------------
api_version = "2024-08-01-preview"
azureDeployment = "askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18"
model = azureDeployment
 
clientImage = AzureOpenAI(
    api_key="b31b5d5abfe940639eb42f9d8a1344da",
    azure_endpoint="https://aoai-farm.bosch-temp.com/api",
    azure_deployment=azureDeployment,
    api_version=api_version,
    default_headers={"genaiplatform-farm-subscription-key": "b31b5d5abfe940639eb42f9d8a1344da"},
)
 
 
# -------------------------------------------------------
# 3. Helper to call the LLM with tracing
# -------------------------------------------------------

def call_llm(prompt: str) -> str:
    """Send a prompt to Azure OpenAI and return the text response.

    Each call is wrapped in an OpenTelemetry span so Phoenix can
    capture the request/response details.
    """
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt}
            ],
        }
    ]

    with tracer.start_as_current_span("azure_openai_chat") as span:
        span.set_attribute("llm.provider", "azure-openai")
        span.set_attribute("llm.model", model)
        span.set_attribute("llm.deployment", azureDeployment)
        span.set_attribute("llm.api_version", api_version)
        span.set_attribute("llm.prompt", prompt)

        response = clientImage.chat.completions.create(
            model=model,
            messages=messages,
        )

        output_text = response.choices[0].message.content
        span.set_attribute("llm.output", output_text)
        span.set_attribute("llm.response_length", len(output_text))

    return output_text


# -------------------------------------------------------
# 4. Simple CLI chat loop
# -------------------------------------------------------

if __name__ == "__main__":
    print("Azure OpenAI + Phoenix chat. Type 'exit' to quit.\n")

    # Optional: run the original demo question once at startup
    demo_question = "Can I use Phoenix Observability in my MCP server code?"
    print("Demo question:")
    print("You:", demo_question)
    demo_answer = call_llm(demo_question)
    print("LLM:", demo_answer)
    print("\nNow you can ask your own questions.\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting chat.")
            break

        if not user_input:
            continue

        if user_input.lower() in {"exit", "quit", "q"}:
            print("Goodbye.")
            break

        answer = call_llm(user_input)
        print("LLM:", answer)