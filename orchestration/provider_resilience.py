"""Deterministic Provider Resilience, Circuit Breaker & Telemetry Wrapper (Stage 4).

Wraps any `LLMProvider` (Gemini, OpenAI, Anthropic, or Mock) with:
  - Bounded deterministic retry policy for transient `LLMProviderError` faults.
  - Explicit 3-state circuit breaker (`CLOSED` -> `OPEN` -> `HALF_OPEN`).
  - Auditable call telemetry (attempts, retries, failures, circuit rejections, latency).
  - Strict fail-closed behavior: never invents fallback prose or weakens gates.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Callable, Dict

from orchestration.llm_adapter import LLMProvider, LLMProviderError, LLMRequest, LLMResponse

PROVIDER_RESILIENCE_VERSION = "provider_resilience.v1.0.0"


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
    failed_calls: int
    circuit_open_rejections: int
    total_latency_ms: float

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ResilientLLMProvider(LLMProvider):
    """Fail-closed circuit-breaker & retry wrapper around any `LLMProvider`."""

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

        self._circuit_state = "CLOSED"
        self._consecutive_failures = 0
        self._opened_at: float | None = None

        self._total_calls = 0
        self._successful_calls = 0
        self._retried_attempts = 0
        self._failed_calls = 0
        self._circuit_open_rejections = 0
        self._total_latency_ms = 0.0

    @property
    def circuit_state(self) -> str:
        if self._circuit_state == "OPEN" and self._opened_at is not None:
            if (self._clock() - self._opened_at) >= self._policy.cooldown_s:
                return "HALF_OPEN"
        return self._circuit_state

    def telemetry(self) -> ProviderTelemetrySnapshot:
        return ProviderTelemetrySnapshot(
            module_version=PROVIDER_RESILIENCE_VERSION,
            wrapped_provider=self._wrapped.config.provider_name,
            wrapped_model=self._wrapped.config.model_name,
            circuit_state=self.circuit_state,
            consecutive_failures=self._consecutive_failures,
            total_calls=self._total_calls,
            successful_calls=self._successful_calls,
            retried_attempts=self._retried_attempts,
            failed_calls=self._failed_calls,
            circuit_open_rejections=self._circuit_open_rejections,
            total_latency_ms=round(self._total_latency_ms, 3),
        )

    def generate(self, request: LLMRequest) -> LLMResponse:
        self._total_calls += 1
        state = self.circuit_state
        if state == "OPEN":
            self._circuit_open_rejections += 1
            self._failed_calls += 1
            raise LLMProviderError(
                f"Circuit breaker OPEN for provider '{self._wrapped.config.provider_name}' "
                f"(consecutive_failures={self._consecutive_failures}). Failing closed."
            )

        last_exc: Exception | None = None
        max_attempts = 1 if state == "HALF_OPEN" else (1 + self._policy.max_retries)
        t0 = self._clock()

        for attempt in range(max_attempts):
            if attempt > 0:
                self._retried_attempts += 1
                backoff = self._policy.base_backoff_s * (2 ** (attempt - 1))
                if backoff > 0.0:
                    self._sleep(backoff)
            try:
                resp = self._wrapped.generate(request)
                self._total_latency_ms += max(0.0, (self._clock() - t0) * 1000.0)
                self._successful_calls += 1
                self._consecutive_failures = 0
                self._circuit_state = "CLOSED"
                self._opened_at = None
                return resp
            except LLMProviderError as exc:
                last_exc = exc

        # All attempts exhausted -> fail closed and update circuit breaker
        self._total_latency_ms += max(0.0, (self._clock() - t0) * 1000.0)
        self._failed_calls += 1
        self._consecutive_failures += 1
        if self._consecutive_failures >= self._policy.failure_threshold or state == "HALF_OPEN":
            self._circuit_state = "OPEN"
            self._opened_at = self._clock()
        raise LLMProviderError(
            f"ResilientLLMProvider exhausted {max_attempts} attempt(s) for "
            f"'{self._wrapped.config.provider_name}': {last_exc}"
        ) from last_exc
