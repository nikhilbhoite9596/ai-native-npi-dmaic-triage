"""Shared engineering schemas, strict input validators, and provenance records (Stage 3A)."""

from dataclasses import dataclass, field
import math
from typing import Any, Dict, Optional


def require_finite_number(
    value: Any,
    name: str,
    *,
    min_value: Optional[float] = None,
    max_value: Optional[float] = None,
    min_inclusive: bool = True,
    max_inclusive: bool = True,
) -> float:
    """Validates that `value` is a real non-boolean finite number within optional bounds."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a real numeric value (int or float, not bool); got {type(value).__name__}.")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{name} must be finite (not NaN or Inf); got {value!r}.")
    if min_value is not None:
        if min_inclusive and fval < min_value:
            raise ValueError(f"{name} must be >= {min_value}; got {fval}.")
        if not min_inclusive and fval <= min_value:
            raise ValueError(f"{name} must be > {min_value}; got {fval}.")
    if max_value is not None:
        if max_inclusive and fval > max_value:
            raise ValueError(f"{name} must be <= {max_value}; got {fval}.")
        if not max_inclusive and fval >= max_value:
            raise ValueError(f"{name} must be < {max_value}; got {fval}.")
    return fval


def require_positive_int(value: Any, name: str, *, min_value: int = 1) -> int:
    """Validates that `value` is an actual integer (not bool or float) >= min_value."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer (not bool or float); got {type(value).__name__}.")
    if value < min_value:
        raise ValueError(f"{name} must be >= {min_value}; got {value}.")
    return value


def require_bool(value: Any, name: str) -> bool:
    """Validates that `value` is strictly a Python bool."""
    if not isinstance(value, bool):
        raise TypeError(f"{name} must be a bool; got {type(value).__name__}.")
    return value


@dataclass(frozen=True)
class ThresholdSpec:
    """Self-describing configurable threshold with explicit sourcing and boundary semantics."""

    name: str
    unit: str
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    warn_below: Optional[float] = None
    boundary_rule: str = "inclusive_pass"
    validation_status: str = "illustrative_default"
    source: str = "Configurable illustrative default; validate against plant/die control plan."


@dataclass(frozen=True)
class EngineeringFinding:
    """Structured advisory or adverse engineering finding."""

    code: str
    severity: str  # "INFO", "WARN", "FAIL"
    metric: str
    message: str
    observed_value: Any = None
    limit_reference: Optional[str] = None


@dataclass(frozen=True)
class CalculationProvenance:
    """Immutable provenance metadata attached to every engineering calculation result."""

    module_version: str
    threshold_profile_version: str
    boundary_convention: str
    advisory_only: bool = True
    details: Dict[str, Any] = field(default_factory=dict)
