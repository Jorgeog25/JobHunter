import os
from collections import ChainMap
from dataclasses import dataclass, field
from pathlib import Path

from agents import OpenAIChatCompletionsModel
from dotenv import dotenv_values
from httpx import AsyncClient
from openai import AsyncOpenAI, omit
from pydantic import TypeAdapter, ValidationError

from .request_hooks import active_model_hooks
from .schemas import Provider

BASE_URLS = {
    "groq": "https://api.groq.com/openai/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "ollama": "http://127.0.0.1:11434/v1",
}
GROQ_FREE_STRUCTURED_MODELS = {"openai/gpt-oss-20b", "openai/gpt-oss-120b"}
TIMEOUT_SECONDS = 60
ROOT_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class ConfigurationError(ValueError):
    pass


class ConsentRequired(ConfigurationError):
    pass


@dataclass(frozen=True)
class ProviderConfig:
    provider: Provider
    model: str
    api_key: str = field(repr=False)


def environment_settings() -> ChainMap:
    dotenv_disabled = os.getenv("PYTHON_DOTENV_DISABLED", "").lower() in {
        "1", "true", "t", "yes", "y", "on",
    }
    file_values = {} if dotenv_disabled else dotenv_values(
        ROOT_ENV_FILE, encoding="utf-8-sig", interpolate=False
    )
    return ChainMap(os.environ, file_values)


def load_provider(consent: str | None) -> ProviderConfig:
    settings = environment_settings()
    try:
        provider = TypeAdapter(Provider).validate_python(
            (settings.get("COMPATIBILITY_PROVIDER", "ollama") or "").strip().lower()
        )
    except ValidationError:
        raise ConfigurationError("The configured provider is unsupported.") from None

    model = (settings.get("COMPATIBILITY_MODEL") or "").strip()
    if not model:
        raise ConfigurationError(
            "Set COMPATIBILITY_MODEL in the repository root .env or in the server process environment."
        )
    if provider == "ollama":
        if "cloud" in model.casefold():
            raise ConfigurationError("Select an installed local Ollama model.")
        return ProviderConfig(provider, model, "ollama")

    if settings.get(f"{provider.upper()}_FREE_TIER_CONFIRMED") != "1":
        raise ConfigurationError("Hosted analysis is disabled for this provider.")
    if provider == "groq" and model not in GROQ_FREE_STRUCTURED_MODELS:
        raise ConfigurationError("Select a documented Groq free-tier structured output model.")
    if consent != provider:
        raise ConsentRequired("Explicit consent for the configured hosted provider is required.")

    api_key = (settings.get(f"{provider.upper()}_API_KEY") or "").strip()
    if not api_key:
        raise ConfigurationError("The configured hosted provider requires an API key.")
    return ProviderConfig(provider, model, api_key)


def create_client(config: ProviderConfig) -> AsyncOpenAI:
    hooks = active_model_hooks.get()
    event_hooks = {"request": [hooks.before_send], "response": [hooks.after_receive]} if hooks else None
    return AsyncOpenAI(
        base_url=BASE_URLS[config.provider],
        api_key=config.api_key,
        default_headers={"OpenAI-Organization": omit, "OpenAI-Project": omit},
        timeout=TIMEOUT_SECONDS,
        max_retries=0,
        http_client=AsyncClient(trust_env=False, follow_redirects=False, event_hooks=event_hooks),
    )


def create_model(config: ProviderConfig, client: AsyncOpenAI) -> OpenAIChatCompletionsModel:
    return OpenAIChatCompletionsModel(model=config.model, openai_client=client)
