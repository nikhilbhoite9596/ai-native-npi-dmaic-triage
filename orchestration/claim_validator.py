"""Structured Engineering Claim Validator with Deterministic Unit Normalization (Stage 3 + 7B).

Upgrades numerical verification beyond regex-only prose matching by validating
typed `EngineeringClaim` objects directly against authoritative `action_register.v1`
calculations with:
  - Exact dimensional unit-conversion equivalence (e.g., 150 um == 0.15 mm, 90 % == 0.9 ratio).
  - Operator verification (`==`, `approx`, `<`, `<=`, `>`, `>=`).
  - Approved calculation source & version registry enforcement (`APPROVED_MODEL_REGISTRY`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

from engineering.commissioning import EngineeringActionRegister

CLAIM_VALIDATOR_VERSION = "claim_validator.v1.1.0"

VALID_COMPARISON_OPERATORS: Tuple[str, ...] = ("==", "approx", "<", "<=", ">", ">=")

# (canonical_family, scale_to_base_unit)
# NOTE: "%" is 0.01 of unitless "ratio" (so 90 % == 0.90 ratio, 0.90 ratio == 90 %)
_UNIT_CONVERSION_TABLE: Dict[str, Tuple[str, float]] = {
    "m": ("length", 1000.0),
    "mm": ("length", 1.0),
    "um": ("length", 1e-3),
    "kN": ("force", 1000.0),
    "N": ("force", 1.0),
    "MPa": ("pressure", 1e6),
    "Pa": ("pressure", 1.0),
    "C": ("temperature_c", 1.0),
    "deg": ("angle", 1.0),
    "s": ("time", 1.0),
    "ms": ("time", 1e-3),
    "%": ("ratio", 0.01),
    "ratio": ("ratio", 1.0),
    "count": ("dimensionless", 1.0),
    "index": ("dimensionless", 1.0),
    "dimensionless": ("dimensionless", 1.0),
}

# Approved deterministic engineering models & versions allowed in EngineeringClaim provenance
APPROVED_MODEL_REGISTRY: Dict[str, FrozenSet[str]] = {
    "spc": frozenset({"spc.v1.0.0", "spc.v1.1.0", "spc.v1.2.0"}),
    "engineering.spc": frozenset({"spc.v1.0.0", "spc.v1.1.0", "spc.v1.2.0"}),
    "commissioning": frozenset({"commissioning.v1.0.0", "commissioning.v1.1.0", "commissioning.v1.2.0", "commissioning.v1.2.1", "commissioning.v1.3.0"}),
    "engineering.commissioning": frozenset({"commissioning.v1.0.0", "commissioning.v1.1.0", "commissioning.v1.2.0", "commissioning.v1.2.1", "commissioning.v1.3.0"}),
    "metrology": frozenset({"metrology_uncertainty.v1.0.0", "metrology_uncertainty.v1.1.0", "metrology_uncertainty.v1.2.0", "metrology_uncertainty.v1.3.0"}),
    "engineering.metrology_uncertainty": frozenset({"metrology_uncertainty.v1.0.0", "metrology_uncertainty.v1.1.0", "metrology_uncertainty.v1.2.0", "metrology_uncertainty.v1.3.0"}),
    "blanking": frozenset({"blanking.v1.0.0"}),
    "engineering.blanking": frozenset({"blanking.v1.0.0"}),
    "tandem": frozenset({"tandem.v1.0.0"}),
    "engineering.tandem": frozenset({"tandem.v1.0.0"}),
    "transfer": frozenset({"transfer.v1.0.0"}),
    "engineering.transfer": frozenset({"transfer.v1.0.0"}),
    "hot_stamping": frozenset({"hot_stamping.v1.0.0"}),
    "engineering.hot_stamping": frozenset({"hot_stamping.v1.0.0"}),
    "investigation": frozenset({"investigation.v1.0.0"}),
    "engineering.investigation": frozenset({"investigation.v1.0.0"}),
}


@dataclass(frozen=True)
class EngineeringClaim:
    """Structured, machine-verifiable engineering claim emitted by an AI agent."""

    claim_id: str
    parameter: str
    value: float
    unit: str
    comparison_operator: str  # "==" | "approx" | "<" | "<=" | ">" | ">="
    evidence_refs: Tuple[str, ...]
    calculation_source: str
    calculation_version: str


@dataclass(frozen=True)
class ClaimValidationIssue:
    """Single validation failure on a structured EngineeringClaim."""

    claim_id: str
    violation_code: str
    detail: str
    offending_value: str


def convert_unit_value(value: float, from_unit: str, to_unit: str) -> float:
    """Converts `value` from `from_unit` to `to_unit` or raises ValueError on incompatible units."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"Value must be a finite number, got {value!r}.")
    if from_unit == to_unit:
        return float(value)
    if from_unit not in _UNIT_CONVERSION_TABLE or to_unit not in _UNIT_CONVERSION_TABLE:
        raise ValueError(f"Unsupported unit conversion: '{from_unit}' -> '{to_unit}'.")
    fam_a, scale_a = _UNIT_CONVERSION_TABLE[from_unit]
    fam_b, scale_b = _UNIT_CONVERSION_TABLE[to_unit]
    if fam_a != fam_b:
        raise ValueError(f"Incompatible unit families: '{from_unit}' ({fam_a}) vs '{to_unit}' ({fam_b}).")
    return float(value) * (scale_a / scale_b)


def is_approved_model_provenance(calculation_source: str, calculation_version: str) -> bool:
    """Checks whether `(calculation_source, calculation_version)` exists in `APPROVED_MODEL_REGISTRY`."""
    src = (calculation_source or "").strip().lower()
    ver = (calculation_version or "").strip()
    allowed_versions = APPROVED_MODEL_REGISTRY.get(src)
    return allowed_versions is not None and ver in allowed_versions


def extract_authoritative_parameters(register: EngineeringActionRegister) -> Dict[str, Tuple[float, str]]:
    """Extracts canonical `(value, unit)` pairs from a frozen `action_register.v1` record."""
    params: Dict[str, Tuple[float, str]] = {
        "action_count": (float(len(register.actions)), "count"),
    }
    spc = register.spc_summary or {}
    ctrl = spc.get("control_summary") or {}
    cap = spc.get("capability_summary") or {}
    diag = spc.get("distributional_diagnostics") or {}

    phys_unit = spc.get("unit") or "dimensionless"
    nelson_list = spc.get("nelson_violations") or []
    mr_list = spc.get("moving_range_violations") or []
    params["nelson_violation_count"] = (float(len(nelson_list)), "count")
    params["mr_violation_count"] = (float(len(mr_list)), "count")

    spec_limits = spc.get("spec_limits") or {}
    for k in ("usl", "lsl", "target"):
        if spec_limits.get(k) is not None:
            params[k] = (float(spec_limits[k]), phys_unit)

    if nelson_list and isinstance(nelson_list[0], dict):
        spec_ref = nelson_list[0].get("spec_reference") or {}
        for k in ("usl", "lsl", "target"):
            if k not in params and spec_ref.get(k) is not None:
                params[k] = (float(spec_ref[k]), phys_unit)

    for key, src_key, unit_kind in (
        ("sample_size", "n_observations", "count"),
        ("x_bar", "center_line_x_bar", phys_unit),
        ("mr_bar", "mr_bar", phys_unit),
        ("sigma_within", "sigma_within", phys_unit),
        ("sigma_overall", "sigma_overall_s", phys_unit),
        ("ucl_i", "ucl_i", phys_unit),
        ("lcl_i", "lcl_i", phys_unit),
        ("ucl_mr", "ucl_mr", phys_unit),
        ("lcl_mr", "lcl_mr", phys_unit),
    ):
        val = ctrl.get(src_key)
        if val is not None and not isinstance(val, bool):
            params[key] = (float(val), unit_kind)

    for key in ("cp", "cpk", "pp", "ppk"):
        val = cap.get(key)
        if val is not None and not isinstance(val, bool):
            params[key] = (float(val), "index")

    for key in ("skewness_g1", "excess_kurtosis_g2", "jarque_bera_p_value", "lag1_autocorrelation_r1", "zero_mr_fraction"):
        val = diag.get(key)
        if val is not None and not isinstance(val, bool):
            unit_kind = "ratio" if key == "zero_mr_fraction" else "dimensionless"
            params[key] = (float(val), unit_kind)

    return params


def validate_engineering_claims(
    claims: Sequence[EngineeringClaim],
    register: EngineeringActionRegister,
    valid_evidence_refs: FrozenSet[str],
    *,
    physical_unit: Optional[str] = None,
    spec_limits: Optional[Dict[str, Optional[float]]] = None,
) -> Tuple[ClaimValidationIssue, ...]:
    """Deterministically validates structured EngineeringClaim objects against action_register.v1."""
    auth_params = extract_authoritative_parameters(register)

    if physical_unit:
        for k in ("x_bar", "mr_bar", "sigma_within", "sigma_overall", "ucl_i", "lcl_i", "ucl_mr", "lcl_mr"):
            if k in auth_params:
                auth_params[k] = (auth_params[k][0], physical_unit)
        if spec_limits:
            for k in ("usl", "lsl", "target"):
                if spec_limits.get(k) is not None:
                    auth_params[k] = (float(spec_limits[k]), physical_unit)

    issues: List[ClaimValidationIssue] = []

    for claim in claims:
        if isinstance(claim.value, bool) or not isinstance(claim.value, (int, float)) or not math.isfinite(claim.value):
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_invalid_structured_claim",
                    "Claim value must be a finite number.",
                    repr(claim.value),
                )
            )
            continue

        if claim.comparison_operator not in VALID_COMPARISON_OPERATORS:
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_invalid_structured_claim",
                    f"Unsupported comparison_operator '{claim.comparison_operator}'.",
                    claim.comparison_operator,
                )
            )
            continue

        if not is_approved_model_provenance(claim.calculation_source, claim.calculation_version):
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_unapproved_calculation_source",
                    (
                        f"Calculation provenance '{claim.calculation_source}@{claim.calculation_version}' "
                        "is not registered in APPROVED_MODEL_REGISTRY."
                    ),
                    f"{claim.calculation_source}@{claim.calculation_version}",
                )
            )

        if not claim.evidence_refs:
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_missing_evidence_ref",
                    "Structured EngineeringClaim omitted evidence_refs.",
                    claim.claim_id,
                )
            )
        else:
            for ref in claim.evidence_refs:
                if ref not in valid_evidence_refs:
                    issues.append(
                        ClaimValidationIssue(
                            claim.claim_id,
                            "critic_invalid_evidence_ref",
                            f"Structured claim cites unknown evidence_ref '{ref}'.",
                            ref,
                        )
                    )

        param_key = claim.parameter.strip().lower()
        if param_key not in auth_params:
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_unsupported_numerical_claim",
                    f"Parameter '{claim.parameter}' is not present in authoritative action_register.v1.",
                    f"{claim.parameter}={claim.value} {claim.unit}",
                )
            )
            continue

        auth_val, auth_unit = auth_params[param_key]
        try:
            if auth_unit == "dimensionless" and claim.unit in ("index", "count", "dimensionless"):
                converted = float(claim.value)
            else:
                converted = convert_unit_value(float(claim.value), claim.unit, auth_unit)
        except ValueError as exc:
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_unit_mismatch",
                    f"Unit mismatch on '{claim.parameter}': {exc}",
                    f"{claim.value} {claim.unit} vs {auth_unit}",
                )
            )
            continue

        tol = max(1e-3, 0.005 * abs(auth_val))
        op = claim.comparison_operator
        ok = False
        if op in ("==", "approx"):
            ok = abs(auth_val - converted) <= tol
        elif op == "<":
            ok = auth_val < converted
        elif op == "<=":
            ok = auth_val <= converted + tol
        elif op == ">":
            ok = auth_val > converted
        elif op == ">=":
            ok = auth_val >= converted - tol

        if not ok:
            issues.append(
                ClaimValidationIssue(
                    claim.claim_id,
                    "critic_unsupported_numerical_claim",
                    (
                        f"Structured claim '{claim.parameter} {op} {claim.value} {claim.unit}' "
                        f"(converted={converted:.6f} {auth_unit}) failed against authoritative "
                        f"value {auth_val:.6f} {auth_unit}."
                    ),
                    f"{claim.parameter}={claim.value} {claim.unit}",
                )
            )

    return tuple(issues)
