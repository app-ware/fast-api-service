"""Service settings, read from environment variables (prefix ``AI_``) or a local ``.env`` file.

Secrets are ``SecretStr`` so they never appear in a repr, a log line or an error message.
The defaults are safe: no credentials (every internal call is refused until configured),
API docs off, production mode.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="AI_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "production"

    # The dedicated server-to-server credential the Nursery API sends as X-Internal-API-Key.
    # Distinct from every other iCare service key. Unset = every /internal call is refused (503).
    internal_api_key: SecretStr | None = None

    # OpenAI-compatible chat-completions provider (OpenRouter by default). Credentials stay here only.
    provider_base_url: str = "https://openrouter.ai/api/v1"
    provider_api_key: SecretStr | None = None
    provider_model: str = ""
    provider_timeout_seconds: float = 20.0
    # OpenRouter routing preferences: deny prompt collection and ask for zero-data-retention endpoints.
    # These are requests to the router, not a contractual retention guarantee.
    provider_openrouter_privacy: bool = True
    provider_temperature: float = 0.3
    # OpenRouter fallback models, tried in order if the primary is unavailable (JSON list in the env).
    provider_fallback_models: list[str] = []
    # OpenRouter reasoning effort. Hidden reasoning can use up the whole output budget and return an
    # empty answer; "minimal" gives 0 reasoning tokens on Gemini Flash models. Empty = provider default.
    provider_reasoning_effort: str | None = "minimal"

    # Overall deadline for one Assist request inside this service (provider call included).
    request_deadline_seconds: float = 25.0
    # Hard cap on the raw request body, checked before JSON parsing.
    max_request_bytes: int = 32_768


@lru_cache
def get_settings() -> Settings:
    return Settings()
