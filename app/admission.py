"""Per-route circuit and bounded single-process quota at the last possible egress point."""

from collections import deque
from collections.abc import Iterator
from contextlib import contextmanager
from time import monotonic, time

from app.config import DevelopmentRoute, RouteApproval, Settings
from app.errors import AIError, model_not_configured


class Admission:
    def __init__(self, settings: Settings, model: str) -> None:
        self.settings = settings
        self.model = model
        self.policy = settings.route_for(model)
        self.active = 0
        self.failures = 0
        self.until = 0.0
        self.probing = False
        self.calls: deque[float] = deque()
        self.blocked = False

    def eligible(self) -> bool:
        s = self.settings
        a = self.policy
        return bool(
            a
            and (not isinstance(a, RouteApproval) or a.expires_at > time())
            and a.model == self.model
            and a.model.strip()
            and a.endpoint.strip()
            and s.provider_base_url.rstrip("/") == "https://openrouter.ai/api/v1"
            and s.provider_enabled
            and s.provider_openrouter_privacy
            and s.provider_api_key
            and s.provider_api_key.get_secret_value()
            and (
                isinstance(a, DevelopmentRoute)
                or s.provider_reasoning_effort is None
                or a.reasoning == s.provider_reasoning_effort
            )
            and not self.blocked
        )

    def available(self) -> bool:
        policy = self.policy
        if not self.eligible() or policy is None:
            return False
        now = monotonic()
        while self.calls and self.calls[0] <= now - 86400:
            self.calls.popleft()
        return not (
            self.until > now
            or self.probing
            or self.active >= policy.concurrent
            or len(self.calls) >= policy.daily
            or (len(self.calls) >= policy.rpm and self.calls[-policy.rpm] > now - 60)
        )

    @contextmanager
    def reserve(self) -> Iterator[None]:
        # Synchronous check and reservation on one event loop.
        if not self.eligible():
            raise model_not_configured()
        if not self.available():
            raise AIError(503, "model_busy", "Writing is temporarily unavailable.")
        probe = self.until > 0
        self.probing = probe
        self.active += 1
        self.calls.append(monotonic())
        try:
            yield
        except AIError as exc:
            if exc.code == "model_not_configured":
                self.blocked = True
            elif exc.code == "provider_busy":
                if self.until <= monotonic():
                    self.until = monotonic() + 30
            elif exc.code in {
                "model_busy",
                "model_unreachable",
                "model_timeout",
                "model_error",
                "model_malformed_output",
            }:
                self.failures += 1
                if probe or self.failures >= 3 or exc.code == "model_busy":
                    self.until = max(self.until, monotonic() + min(300, 30 * 2 ** min(self.failures // 3, 3)))
            raise
        else:
            if probe or not self.until:
                self.failures = 0
                self.until = 0
        finally:
            if probe:
                self.probing = False
            self.active -= 1
