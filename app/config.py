"""Service settings, read from environment variables (prefix ``AI_``) or a local ``.env`` file.

Secrets are ``SecretStr`` so they never appear in a repr, a log line or an error message.
The defaults are safe: no credentials (every internal call is refused until configured),
API docs off, production mode.
"""

import ctypes
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

FREE_MODEL = r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9][A-Za-z0-9_.-]*:free$"
MODEL = FREE_MODEL.replace(":free", "(:free)?")


class Route(BaseModel):
    """A single pinned endpoint and its shared inference limits."""

    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    model: str = Field(pattern=MODEL)
    endpoint: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*(/[a-zA-Z0-9][a-zA-Z0-9_.-]*)*$")
    reasoning: Literal["none", "minimal", "low", "medium", "high", "xhigh"] | None = None
    rpm: int = Field(gt=0, le=10000)
    daily: int = Field(gt=0, le=1000000)
    concurrent: int = Field(gt=0, le=1000)


class DevelopmentRoute(Route):
    """Explicit, revocable authorization for test data only."""

    model: str = Field(pattern=FREE_MODEL)
    roles: list[Literal["generation", "classification"]] = Field(min_length=1, max_length=2)
    # provider_default permits endpoints that may log or train on prompts. Fabricated data only.
    # RouteApproval has no such field, so staging and production always require strict privacy.
    privacy: Literal["strict", "provider_default"] = "strict"


class PriceCaps(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    prompt: float = Field(ge=0)
    completion: float = Field(ge=0)
    request: float = Field(ge=0)


class RouteApproval(Route):
    """Expiring operator evidence for one exact model/endpoint, reviewed outside inference."""

    environment: Literal["staging", "production"] | None = None
    expires_at: int
    license_review: str = Field(min_length=1)
    pricing_review: str = Field(min_length=1)
    compatibility_review: str = Field(min_length=1)
    privacy_review: str = Field(min_length=1)
    free_open_source: bool
    strict_zdr: Literal[True]
    single_process_verified: Literal[True]
    max_price: PriceCaps | None = None
    max_cost_usd: float = Field(0, ge=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_cost(self) -> Self:
        if self.model.endswith(":free"):
            if not self.free_open_source or self.max_price or self.max_cost_usd:
                raise ValueError("Free approvals require free licensing and zero cost")
        elif not self.max_price or not self.max_cost_usd or self.environment != "production":
            raise ValueError("Paid approvals require production price and cost limits")
        return self


class Settings(BaseSettings):
    development_routes: list[DevelopmentRoute] = Field(default_factory=list)
    provider_cost_policy: Literal["free_only", "paid_allowed"] = "free_only"
    classifier_max_tokens: int = Field(512, gt=0)
    classifier_model: str = ""
    # Ordered alternatives when a reviewer is busy or unusable. Development routes only.
    classifier_fallback_models: list[str] = Field(default_factory=list)
    classifier_approval: RouteApproval | None = None
    classifier_reserve_seconds: float = Field(6.0, gt=0, allow_inf_nan=False)
    route_approval: RouteApproval | None = None
    route_approvals: list[RouteApproval] = Field(default_factory=list)
    model_config = SettingsConfigDict(
        hide_input_in_errors=True,
        env_prefix="AI_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["development", "test", "staging", "production"] = "production"

    # The dedicated server-to-server credential the Nursery API sends as X-Internal-API-Key.
    # Distinct from every other iCare service key. Unset = every /internal call is refused (503).
    internal_api_key: SecretStr | None = None

    # OpenAI-compatible chat-completions provider (OpenRouter only). Credentials stay here only.
    provider: Literal["openrouter"] = "openrouter"
    provider_enabled: bool = False
    provider_credential_source: Literal["environment", "live-dpapi"] = "environment"
    provider_base_url: str = "https://openrouter.ai/api/v1"
    provider_api_key: SecretStr | None = None
    provider_model: str = ""
    provider_timeout_seconds: float = Field(20.0, gt=0, allow_inf_nan=False)
    # OpenRouter routing preferences: deny prompt collection and ask for zero-data-retention endpoints.
    # These are requests to the router, not a contractual retention guarantee.
    provider_openrouter_privacy: bool = True
    provider_temperature: float = Field(0.3, ge=0, le=2, allow_inf_nan=False)
    provider_max_tokens: int | None = Field(None, gt=0)
    provider_fallback_models: list[str] = Field(default_factory=list)
    provider_fallback_reserve_seconds: float = Field(4.0, gt=0, allow_inf_nan=False)
    # Also try the next model after an unusable answer or a request the model does not accept.
    provider_fallback_on_rejected: bool = False
    provider_reasoning_effort: str | None = None
    # Zero disables the single retry after an explicit shared-pool rejection.
    provider_shared_pool_retry_max_wait_seconds: float = Field(0, ge=0, le=60, allow_inf_nan=False)
    # Overall deadline for one Assist request inside this service (provider call included).
    request_deadline_seconds: float = Field(25.0, gt=0, allow_inf_nan=False)
    # Hard cap on the raw request body, checked before JSON parsing.
    max_request_bytes: int = 32_768

    @property
    def models(self) -> list[str]:
        return [self.provider_model, *self.provider_fallback_models]

    @property
    def classifier_models(self) -> list[str]:
        return [self.classifier_model, *self.classifier_fallback_models]

    def route_for(self, model: str, *, classifier: bool = False) -> Route | None:
        if self.development_routes:
            role = "classification" if classifier else "generation"
            return next((r for r in self.development_routes if r.model == model and role in r.roles), None)
        if classifier:
            return self.classifier_approval
        if model == self.provider_model and self.route_approval:
            return self.route_approval
        return next((a for a in self.route_approvals if a.model == model), None)

    @model_validator(mode="after")
    def validate_routes(self) -> Self:
        if self.provider_credential_source == "live-dpapi" and self.app_env != "development":
            raise ValueError("The local live key is restricted to development")
        paid = self.provider_cost_policy == "paid_allowed"
        if paid and self.app_env != "production":
            raise ValueError("Paid inference requires explicit production authorization")
        pattern = MODEL if paid else FREE_MODEL
        if self.provider_model or self.provider_fallback_models:
            if any(not re.fullmatch(pattern, model) for model in self.models):
                raise ValueError("Expected vendor/model with :free required for free-only inference")
            if len({m.casefold() for m in self.models}) != len(self.models):
                raise ValueError("Duplicate provider model")
        if self.route_approval and self.route_approvals:
            raise ValueError("Set only one of AI_ROUTE_APPROVAL and AI_ROUTE_APPROVALS")
        approved = [a.model.casefold() for a in self.route_approvals]
        if len(set(approved)) != len(approved):
            raise ValueError("Each model may have only one approved endpoint")
        if self.classifier_model and not re.fullmatch(pattern, self.classifier_model):
            raise ValueError("Invalid classifier for the configured cost policy")
        if self.classifier_fallback_models:
            if not self.development_routes:
                raise ValueError("Classifier fallbacks require development routes")
            if any(not re.fullmatch(FREE_MODEL, model) for model in self.classifier_models):
                raise ValueError("Classifier fallbacks require vendor/model:free")
            if len({m.casefold() for m in self.classifier_models}) != len(self.classifier_models):
                raise ValueError("Duplicate classifier model")
        approvals = [*self.route_approvals, self.route_approval, self.classifier_approval]
        for approval in approvals:
            if approval and approval.environment and approval.environment != self.app_env:
                raise ValueError("Approval environment mismatch")
            if approval and not re.fullmatch(pattern, approval.model):
                raise ValueError("Approval conflicts with cost policy")
        if self.development_routes:
            if self.app_env != "development" or any(approvals):
                raise ValueError("Development authorizations cannot be mixed with deployment approvals")
            if len({r.model.casefold() for r in self.development_routes}) != len(self.development_routes):
                raise ValueError("Specify one development endpoint per model")
            for route in self.development_routes:
                if "generation" in route.roles and route.model not in self.models:
                    raise ValueError("Development route missing from generation order")
                if "classification" in route.roles and route.model not in self.classifier_models:
                    raise ValueError("Development classifier mismatch")
        if self.classifier_approval:
            judge = self.classifier_approval
            if judge.model != self.classifier_model:
                raise ValueError("Classifier approval must match the classifier model")
            for record in self.route_approvals or ([self.route_approval] if self.route_approval else []):
                if record.model.casefold() == judge.model.casefold() and record != judge:
                    raise ValueError("A shared model must have identical route restrictions and quotas")
        return self


def _live_key() -> SecretStr:
    """Read only the dedicated Windows development credential. Never export it."""
    if os.name != "nt":
        raise OSError("Windows DPAPI required")

    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    path = Path(os.environ["LOCALAPPDATA"]) / "iCare-OpenRouter-Dev" / "live.dpapi"
    encrypted = bytes.fromhex(path.read_text(encoding="utf-8-sig").strip())
    buffer = ctypes.create_string_buffer(encrypted)
    source = Blob(len(encrypted), ctypes.addressof(buffer))
    target = Blob()
    # CRYPTPROTECT_UI_FORBIDDEN keeps a service from displaying an interactive prompt.
    if not ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(source), None, None, None, None, 1, ctypes.byref(target)
    ):
        raise OSError("Protected credential unavailable")
    try:
        key = ctypes.string_at(target.data, target.size).decode("utf-16-le")
        if not key.startswith("sk-or-") or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("Invalid development credential")
        return SecretStr(key)
    finally:
        ctypes.memset(target.data, 0, target.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(target.data))


@lru_cache
def get_settings() -> Settings:
    # A deployment must never inherit an ignored local .env, even partially.
    deployed = os.getenv("AI_APP_ENV", "").lower() in ("production", "staging")
    settings = Settings(_env_file=None) if deployed else Settings()
    if settings.app_env in ("production", "staging") and settings.provider_enabled:
        approvals = [*settings.route_approvals, settings.route_approval, settings.classifier_approval]
        if (
            not deployed
            or not settings.internal_api_key
            or not settings.provider_api_key
            or (
                settings.internal_api_key == settings.provider_api_key
                or not settings.provider_openrouter_privacy
                or settings.provider_base_url.rstrip("/") != "https://openrouter.ai/api/v1"
                or not any(settings.route_for(model) for model in settings.models)
                or any(a and a.environment != settings.app_env for a in approvals)
            )
        ):
            raise ValueError("Missing or incompatible deployment credentials or route policy")
    if settings.provider_credential_source == "live-dpapi":
        # Never fall through to an old dotenv key when DPAPI is selected.
        settings.provider_api_key = None
        if settings.provider_enabled:
            try:
                settings.provider_api_key = _live_key()
            except (OSError, ValueError, KeyError):
                logging.getLogger("icare_ai").warning("live_development_credential_unavailable")
    return settings
