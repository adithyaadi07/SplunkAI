import os
from openai import AzureOpenAI


# -------------------------------------------------------
# Azure OpenAI client configuration (basic example)
# -------------------------------------------------------
# You can either keep these hard-coded (for a quick demo)
# or set them as environment variables for better security.

API_KEY = os.getenv("AZURE_OPENAI_API_KEY", "b31b5d5abfe940639eb42f9d8a1344da")
ENDPOINT = os.getenv("AZURE_OPENAI_ENDPOINT", "https://aoai-farm.bosch-temp.com/api")
API_VERSION = os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview")
DEPLOYMENT = os.getenv("AZURE_OPENAI_DEPLOYMENT", "askbosch-prod-farm-openai-gpt-4o-mini-2024-07-18")
MODEL = DEPLOYMENT


client = AzureOpenAI(
    api_key=API_KEY,
    azure_endpoint=ENDPOINT,
    azure_deployment=DEPLOYMENT,
    api_version=API_VERSION,
    default_headers={"genaiplatform-farm-subscription-key": API_KEY},
)


def call_llm(prompt: str) -> str:
    """Send a basic prompt to Azure OpenAI and return the response text."""
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "text", "text": prompt},
            ],
        }
    ]

    response = client.chat.completions.create(
        model=MODEL,
        messages=messages,
    )

    return response.choices[0].message.content


if __name__ == "__main__":
    print("Basic Azure OpenAI demo (no tracing).")
    user_prompt = input("Enter your prompt: ")

    if not user_prompt.strip():
        print("No prompt entered. Exiting.")
    else:
        reply = call_llm(user_prompt)
        print("\nLLM response:\n")
        print(reply)
