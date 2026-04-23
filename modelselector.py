import os
from typing import Dict

from dotenv import load_dotenv
from openai import AzureOpenAI


# -------------------------------------------------------
# Configuration: API key and available models
# -------------------------------------------------------

# Load .env just like in the ConnectLLMBasic notebook so this script
# can reuse the same AZURE_OPENAI_* settings.
load_dotenv()

# Primary configuration from the notebook-style env vars, with farm
# subscription key fallbacks. Finally, fall back to the same hard-coded
# key and endpoint used in llmconnect.py so this script "just works"
# in your current environment.
API_KEY = (
    os.getenv("AZURE_OPENAI_API_KEY")
    or os.getenv("GENAIPLATFORM_FARM_SUBSCRIPTION_KEY")
    or os.getenv("FARM_API_KEY")
    or "b31b5d5abfe940639eb42f9d8a1344da"
)

AZURE_ENDPOINT = os.getenv(
    "AZURE_OPENAI_ENDPOINT",
    "https://aoai-farm.bosch-temp.com/api",
)


class ModelConfig:
    def __init__(self, name: str, deployment: str, model: str, api_version: str) -> None:
        self.name = name
        self.deployment = deployment
        self.model = model
        self.api_version = api_version


# Models accessible with the personal developer subscription
MODELS: Dict[str, ModelConfig] = {
    "1": ModelConfig(
        name="GPT-4o Mini",
        deployment="askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18",
        model="askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18",
        api_version="2024-08-01-preview",
    ),
}


def select_model() -> ModelConfig:
    """Prompt the user to choose a model from the MODELS dict."""
    print("Available LLM Farm models:\n")
    for key, cfg in MODELS.items():
        print(f"  {key}. {cfg.name} (deployment: {cfg.deployment})")

    while True:
        choice = input("\nSelect model number (or 'q' to quit): ").strip()
        if choice.lower() in {"q", "quit", "exit"}:
            raise SystemExit("Exiting.")
        if choice in MODELS:
            return MODELS[choice]
        print("Invalid choice, please try again.")


def build_client(cfg: ModelConfig) -> AzureOpenAI:
    """Create an AzureOpenAI client for the selected deployment."""
    return AzureOpenAI(
        api_key=API_KEY,
        azure_endpoint=AZURE_ENDPOINT,
        azure_deployment=cfg.deployment,
        api_version=cfg.api_version,
        default_headers={"genaiplatform-farm-subscription-key": API_KEY},
    )


def call_llm(client: AzureOpenAI, cfg: ModelConfig, prompt: str) -> str:
    """Send a prompt to the selected model and return the text response."""
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
            ],
        }
    ]

    response = client.chat.completions.create(
        model=cfg.model,
        messages=messages,
    )

    return response.choices[0].message.content


if __name__ == "__main__":
    print("LLM Farm multi-model selector (AzureOpenAI Python SDK)\n")

    model_cfg = select_model()
    client = build_client(model_cfg)

    print(f"\nYou selected: {model_cfg.name}")
    print(f"Deployment: {model_cfg.deployment}")
    print(f"API version: {model_cfg.api_version}\n")

    while True:
        user_prompt = input("Enter your prompt (or 'q' to change model / quit): ").strip()
        if user_prompt.lower() in {"q", "quit", "exit"}:
            # Optionally let the user pick a new model instead of quitting entirely
            change = input("Type 'm' to choose another model, or anything else to exit: ").strip()
            if change.lower() == "m":
                model_cfg = select_model()
                client = build_client(model_cfg)
                print(f"\nSwitched to: {model_cfg.name}\n")
                continue
            print("Goodbye.")
            break

        if not user_prompt:
            continue

        answer = call_llm(client, model_cfg, user_prompt)
        print("\nLLM response:\n")
        print(answer)
        print("\n---\n")
