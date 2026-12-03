"""Chat model factory.

- Model specs are `provider:model` strings for `init_chat_model`; which model and reasoning
  effort each call uses is set in `llm_calls.py` (default `openai:gpt-6-luna` everywhere).
- With `AI_GATEWAY_API_KEY` set (and no direct provider key for that provider) the model is
  reached through the Vercel AI Gateway's OpenAI-compatible endpoint, with the gateway id
  `<provider>/<model>` (e.g. `openai/gpt-6-luna`).
- No key at all: `ModelUnavailable` is raised; the app still starts and `/agent` answers 503
  with a clear message.
- `MODEL_TEMPERATURE` is passed only when set (reasoning models may reject it).
- `reasoning_effort` is sent to OpenAI models (directly or through the gateway); other
  providers get none.
"""
from __future__ import annotations

import os
from typing import Any

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel

GATEWAY_BASE_URL = "https://ai-gateway.vercel.sh/v1"
PROVIDER_KEYS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"}


class ModelUnavailable(RuntimeError):
    pass


def split_spec(spec: str) -> tuple[str, str]:
    if ":" in spec:
        provider, name = spec.split(":", 1)
    elif "/" in spec:
        provider, name = spec.split("/", 1)
    else:
        provider, name = "openai", spec
    return provider.strip(), name.strip()


def model_route(spec: str) -> str:
    """'direct', 'gateway' or 'none' (no credentials) — never reveals a key."""
    provider, _ = split_spec(spec)
    if os.environ.get(PROVIDER_KEYS.get(provider, f"{provider.upper()}_API_KEY")):
        return "direct"
    if os.environ.get("AI_GATEWAY_API_KEY"):
        return "gateway"
    return "none"


def make_model(spec: str, temperature: float | None = None, reasoning_effort: str | None = None,
               **extra: Any) -> BaseChatModel:
    provider, name = split_spec(spec)
    route = model_route(spec)
    kwargs: dict[str, Any] = dict(extra)
    if temperature is not None:
        kwargs["temperature"] = temperature
    if reasoning_effort and (provider == "openai" or route == "gateway"):
        kwargs["reasoning_effort"] = reasoning_effort
    if route == "direct":
        return init_chat_model(f"{provider}:{name}", **kwargs)
    if route == "gateway":
        return init_chat_model(
            f"{provider}/{name}",
            model_provider="openai",
            base_url=os.environ.get("AI_GATEWAY_BASE_URL", GATEWAY_BASE_URL),
            api_key=os.environ["AI_GATEWAY_API_KEY"],
            use_responses_api=False,
            **kwargs,
        )
    raise ModelUnavailable(
        f"No model credentials configured for '{spec}'. Set {PROVIDER_KEYS.get(provider, 'the provider API key')} "
        "or AI_GATEWAY_API_KEY (Vercel AI Gateway) in the environment or the repo-root .env."
    )
