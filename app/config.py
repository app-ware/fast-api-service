"""Service settings, read from environment variables (prefix ``AI_``) or a local ``.env`` file.

Secrets are ``SecretStr`` so they never appear in a repr, a log line or an error message.
The defaults are safe: no credentials (every internal call is refused until configured),
API docs off, production mode.
"""

from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class RouteApproval(BaseModel):
    """Expiring operator evidence for one exact model/endpoint, reviewed outside inference."""

    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    model: str = Field(pattern=r"^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+(:free)?$")
    endpoint: str = Field(pattern=r"^[a-zA-Z0-9_./-]+$")
    reasoning: str | None = None
    expires_at: int
    license_review: str = Field(min_length=1)
    pricing_review: str = Field(min_length=1)
    compatibility_review: str = Field(min_length=1)
    privacy_review: str = Field(min_length=1)
    free_open_source: Literal[True]
    strict_zdr: Literal[True]
    single_process_verified: Literal[True]
    rpm: int = Field(gt=0, le=10000)
    daily: int = Field(gt=0, le=1000000)
    concurrent: int = Field(gt=0, le=1000)


class Settings(BaseSettings):
    route_approval: RouteApproval | None = None
    model_config = SettingsConfigDict(
        env_prefix="AI_", env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "production"

    # The dedicated server-to-server credential the Nursery API sends as X-Internal-API-Key.
    # Distinct from every other iCare service key. Unset = every /internal call is refused (503).
    internal_api_key: SecretStr | None = None

    # OpenAI-compatible chat-completions provider (OpenRouter only). Credentials stay here only.
    provider_base_url: str = "https://openrouter.ai/api/v1"
    provider_api_key: SecretStr | None = None
    provider_model: str = ""
    provider_timeout_seconds: float = 20.0
    # OpenRouter routing preferences: deny prompt collection and ask for zero-data-retention endpoints.
    # These are requests to the router, not a contractual retention guarantee.
    provider_openrouter_privacy: bool = True
    provider_temperature: float = 0.3
    # Nonempty legacy fallback lists disable unqualified routing.
    provider_fallback_models: list[str] = []
    provider_reasoning_effort: str | None = None
    # Overall deadline for one Assist request inside this service (provider call included).
    request_deadline_seconds: float = 25.0
    # Hard cap on the raw request body, checked before JSON parsing.
    max_request_bytes: int = 32_768


@lru_cache
def get_settings() -> Settings:
    return Settings()
