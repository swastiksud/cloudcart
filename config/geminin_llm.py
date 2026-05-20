from dataclasses import dataclass
import os
from typing import Any, Dict
import requests


@dataclass
class GemininConfig:
    api_key: str
    model: str
    endpoint: str


def load_config() -> GemininConfig:
    """Load Geminin (Gemini-like) LLM configuration from environment variables.

    Environment variables read:
    - GEMINI_API_KEY or GEMININ_API_KEY
    - GEMINI_MODEL or GEMININ_MODEL
    - GEMINI_ENDPOINT or GEMININ_ENDPOINT
    """
    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GEMININ_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY (or GEMININ_API_KEY) not set in environment")

    model = os.getenv("GEMINI_MODEL") or os.getenv("GEMININ_MODEL") or "gemini-flash-latest"

    endpoint = (
        os.getenv("GEMINI_ENDPOINT")
        or os.getenv("GEMININ_ENDPOINT")
        or f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    )

    return GemininConfig(api_key=api_key, model=model, endpoint=endpoint)


def create_client(config: GemininConfig):
    """Create a minimal client callable for the Geminin endpoint.

    Returns a function `call(prompt: str, **kwargs) -> Dict[str, Any]` that sends the
    request and returns the parsed JSON response.
    """

    def call(prompt: str, **kwargs) -> Dict[str, Any]:
        headers = {
            "Content-Type": "application/json",
            # Some Gemini endpoints accept an API key header named X-goog-api-key
            "X-goog-api-key": config.api_key,
        }

        payload = {
            "contents": [
                {
                    "parts": [
                        {"text": prompt},
                    ]
                }
            ]
        }
        # Merge any extra fields into the payload (for advanced options)
        payload.update(kwargs)

        resp = requests.post(config.endpoint, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        return resp.json()

    return call


__all__ = ["GemininConfig", "load_config", "create_client"]
