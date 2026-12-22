"""Deterministic Provider Resilience, Thread-Safe Circuit Breaker & Telemetry Wrapper (Stage 4 + 7H).

Wraps any `LLMProvider` (Gemini, OpenAI, Anthropic, or Mock) with:
  - Thread-safe (`threading.RLock`) 3-state circuit breaker (`CLOSED` -> `OPEN` -> `HALF_OPEN`).
  - Transient vs. permanent error classification (`is_transient` flag on `LLMProviderError`):
    permanent errors (e.g., missing API key, HTTP 400/401/403, invalid schema) fail
    immediately without burning retry budgets.
  - Auditable call telemetry and strict fail-closed error propagation.
"""

from __future__ import annotations

import threading
import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict, Tuple

from orchestration.llm_adapter import LLMProvider, LLMProviderError, LLMRequest, LLMResponse

PROVIDER_RESILIENCE_VERSION = "provider_resilience.v1.2.0"

_PERMANENT_ERROR_MARKERS: Tuple[str, ...] = (
    "api key",
    "missing env",
    "unauthorized",
    "forbidden",
    "http 400",
    "http 401",
    "http 403",
    "invalid json",
    "non-object json",
)


def is_transient_provider_error(exc: LLMProviderError) -> bool:
    """Determines whether an LLMProviderError is eligible for retry."""
    explicit = getattr(exc, "is_transient", None)
    if isinstance(explicit, bool):
        return explicit
    msg = str(exc).lower()
    for marker in _PERMANENT_ERROR_MARKERS:
        if marker in msg:
            return False
    return True


@dataclass(frozen=True)
class ResiliencePolicy:
    """Configuration for bounded retries and fail-closed circuit breaking."""

    max_retries: int = 2
    base_backoff_s: float = 0.0  # Default 0.0 for deterministic zero-sleep CI
    failure_threshold: int = 3
    cooldown_s: float = 30.0

    def __post_init__(self) -> None:
        if self.max_retries < 0:
            raise ValueError("max_retries must be >= 0.")
        if self.base_backoff_s < 0.0:
            raise ValueError("base_backoff_s must be >= 0.0.")
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1.")
        if self.cooldown_s < 0.0:
            raise ValueError("cooldown_s must be >= 0.0.")


@dataclass(frozen=True)
class ProviderTelemetrySnapshot:
    """Auditable telemetry snapshot for a ResilientLLMProvider."""

    module_version: str
    wrapped_provider: str
    wrapped_model: str
    circuit_state: str
    consecutive_failures: int
    total_calls: int
    successful_calls: int
    retried_attempts: int
    permanent_failures: int
    failed_calls: int
    circuit_open_rejections: int
    total_latency_ms: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ResilientLLMProvider(LLMProvider):
    """Thread-safe, fail-closed circuit-breaker & retry wrapper around any `LLMProvider`."""

    def __init__(
        self,
        wrapped: LLMProvider,
        policy: ResiliencePolicy = ResiliencePolicy(),
        *,
        clock_fn: Callable[[], float] = time.monotonic,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        super().__init__(wrapped.config)
        self._wrapped = wrapped
        self._policy = policy
        self._clock = clock_fn
        self._sleep = sleep_fn
        self._lock = threading.RLock()

        self._circuit_state = "CLOSED"
        self._consecutive_failures = 0
        self._opened_at: float | None = None
        self._half_open_probe_in_flight: bool = False

        self._total_calls = 0
        self._successful_calls = 0
        self._retried_attempts = 0
        self._permanent_failures = 0
        self._failed_calls = 0
        self._circuit_open_rejections = 0
        self._total_latency_ms = 0.0

    @property
    def circuit_state(self) -> str:
        with self._lock:
            if self._circuit_state == "OPEN" and self._opened_at is not None:
                if (self._clock() - self._opened_at) >= self._policy.cooldown_s:
                    return "HALF_OPEN"
            return self._circuit_state

    def telemetry(self) -> ProviderTelemetrySnapshot:
        with self._lock:
            return ProviderTelemetrySnapshot(
                module_version=PROVIDER_RESILIENCE_VERSION,
                wrapped_provider=self._wrapped.config.provider_name,
                wrapped_model=self._wrapped.config.model_name,
                circuit_state=self.circuit_state,
                consecutive_failures=self._consecutive_failures,
                total_calls=self._total_calls,
                successful_calls=self._successful_calls,
                retried_attempts=self._retried_attempts,
                permanent_failures=self._permanent_failures,
                failed_calls=self._failed_calls,
                circuit_open_rejections=self._circuit_open_rejections,
                total_latency_ms=round(self._total_latency_ms, 3),
            )

    def generate(self, request: LLMRequest) -> LLMResponse:
        is_half_open_probe = False
        with self._lock:
            self._total_calls += 1
            state = self.circuit_state
            if state == "OPEN":
                self._circuit_open_rejections += 1
                self._failed_calls += 1
                raise LLMProviderError(
                    f"Circuit breaker OPEN for provider '{self._wrapped.config.provider_name}' "
                    f"(consecutive_failures={self._consecutive_failures}). Failing closed.",
                    is_transient=True,
                )
            if state == "HALF_OPEN":
                if self._half_open_probe_in_flight:
                    self._circuit_open_rejections += 1
                    self._failed_calls += 1
                    raise LLMProviderError(
                        f"Circuit breaker HALF_OPEN probe already in flight for provider "
                        f"'{self._wrapped.config.provider_name}'. Rejecting concurrent request.",
                        is_transient=True,
                    )
                self._circuit_state = "HALF_OPEN"
                self._half_open_probe_in_flight = True
                is_half_open_probe = True

        last_exc: LLMProviderError | None = None
        max_attempts = 1 if is_half_open_probe else (1 + self._policy.max_retries)
        t0 = self._clock()
        local_retries = 0
        is_perm = False
        probe_released = False

        try:
            for attempt in range(max_attempts):
                if attempt > 0:
                    local_retries += 1
                    backoff = self._policy.base_backoff_s * (2 ** (attempt - 1))
                    if backoff > 0.0:
                        self._sleep(backoff)
                try:
                    resp = self._wrapped.generate(request)
                    elapsed_ms = max(0.0, (self._clock() - t0) * 1000.0)
                    with self._lock:
                        self._total_latency_ms += elapsed_ms
                        self._retried_attempts += local_retries
                        self._successful_calls += 1
                        self._consecutive_failures = 0
                        self._circuit_state = "CLOSED"
                        self._opened_at = None
                        if is_half_open_probe:
                            self._half_open_probe_in_flight = False
                            probe_released = True
                    return resp
                except LLMProviderError as exc:
                    last_exc = exc
                    if not is_transient_provider_error(exc):
                        is_perm = True
                        break

            elapsed_ms = max(0.0, (self._clock() - t0) * 1000.0)
            with self._lock:
                self._total_latency_ms += elapsed_ms
                self._retried_attempts += local_retries
                self._failed_calls += 1
                if is_perm:
                    self._permanent_failures += 1
                self._consecutive_failures += 1
                if is_half_open_probe:
                    self._half_open_probe_in_flight = False
                    probe_released = True
                if self._consecutive_failures >= self._policy.failure_threshold or is_half_open_probe:
                    self._circuit_state = "OPEN"
                    self._opened_at = self._clock()
            raise LLMProviderError(
                f"ResilientLLMProvider failed ({'permanent' if is_perm else f'exhausted {max_attempts} attempt(s)'}) "
                f"for '{self._wrapped.config.provider_name}': {last_exc}",
                is_transient=not is_perm,
            ) from last_exc
        finally:
            if is_half_open_probe and not probe_released:
                with self._lock:
                    self._half_open_probe_in_flight = False
                    self._circuit_state = "OPEN"
                    self._opened_at = self._clock()
