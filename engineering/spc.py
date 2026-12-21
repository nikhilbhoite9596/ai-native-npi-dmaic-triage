"""Deterministic Batch CSV Ingestion, I-MR Control Charts, Nelson Rules, and Capability Analysis.

Authoritative, stdlib-only, advisory-only statistical process control (SPC) engine for
Stamping Expert Phase A.

Key statistical invariants:
  - Stability precedes capability: an acceptable descriptive Cp/Cpk NEVER proves a process
    is in statistical control or ready for buyoff.
  - Control limits (UCL/LCL around x-bar) are strictly separated from engineering
    specification limits (USL/LSL).
  - Short-term capability (Cp/Cpk) for individual sequential observations uses within-subgroup
    sigma_hat = MR_bar / d2 (d2 = 1.128 for n=2 moving ranges); overall performance (Pp/Ppk)
    uses sample standard deviation s = sqrt(sum((x_i - x_bar)^2) / (n - 1)).
  - Every Nelson-rule violation carries reproducible provenance: rule_id, evidence_row_ids,
    observation_timestamps, evaluated_window, applicable_threshold, observed_statistic,
    reference_center_line, spec_reference, and evaluation_result.
  - Fail-closed on duplicate CSV headers, ambiguous column mappings, unsupported or
    mismatched units, missing/non-monotonic timestamps, NaN/Inf/boolean values, or
    insufficient observations.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

MODULE_VERSION = "spc.v1.0.0"
D2_MOVING_RANGE_N2 = 1.128
D4_MOVING_RANGE_N2 = 3.267

SUPPORTED_UNITS: Tuple[str, ...] = ("mm", "um", "kN", "MPa", "deg", "C", "s", "%")

# Canonical column aliases accepted when mapping CSV headers; multiple matches -> ambiguous error
_COLUMN_ALIASES: Dict[str, Tuple[str, ...]] = {
    "row_id": ("row_id", "stroke_id", "sample_id", "id"),
    "timestamp": ("timestamp", "observed_at", "datetime", "time"),
    "value": ("value", "measurement", "measured_value", "reading"),
    "unit": ("unit", "units", "uom"),
}


@dataclass(frozen=True)
class SPCPolicyProfile:
    """Versioned SPC & Nelson-rule policy profile."""

    policy_profile_id: str = "spc-policy.v1.0.0"
    min_sample_size_capability: int = 25
    min_sample_size_control: int = 10
    cpk_pass_min: float = 1.33
    cpk_review_min: float = 1.00
    ppk_pass_min: float = 1.33
    enabled_nelson_rules: Tuple[int, ...] = (1, 2, 3, 4, 5, 6, 7, 8)
    critical_nelson_rules: Tuple[int, ...] = (1,)
    require_monotonic_timestamps: bool = True
    advisory_only: bool = True

    def __post_init__(self) -> None:
        if not self.advisory_only:
            raise ValueError("SPCPolicyProfile.advisory_only must remain True.")
        if self.min_sample_size_control < 2:
            raise ValueError("min_sample_size_control must be >= 2.")
        if self.min_sample_size_capability < self.min_sample_size_control:
            raise ValueError("min_sample_size_capability must be >= min_sample_size_control.")
        for rule in self.enabled_nelson_rules:
            if rule not in (1, 2, 3, 4, 5, 6, 7, 8):
                raise ValueError(f"Unsupported Nelson rule ID: {rule}.")
        for rule in self.critical_nelson_rules:
            if rule not in self.enabled_nelson_rules:
                raise ValueError(f"Critical Nelson rule {rule} must be in enabled_nelson_rules.")


def default_spc_policy() -> SPCPolicyProfile:
    return SPCPolicyProfile()


@dataclass(frozen=True)
class BatchObservation:
    """Single validated sequential measurement with evidence traceability."""

    row_id: str
    timestamp: str
    value: float
    unit: str
    source_line_number: int


@dataclass(frozen=True)
class SpecLimits:
    """Engineering specification limits (distinct from control-chart limits)."""

    parameter_name: str
    unit: str
    lsl: Optional[float] = None
    usl: Optional[float] = None
    target: Optional[float] = None

    def __post_init__(self) -> None:
        if self.unit not in SUPPORTED_UNITS:
            raise ValueError(f"Unsupported specification unit '{self.unit}'. Supported: {SUPPORTED_UNITS}.")
        if self.lsl is None and self.usl is None:
            raise ValueError("At least one of lsl or usl must be specified.")
        for name, val in (("lsl", self.lsl), ("usl", self.usl), ("target", self.target)):
            if val is not None:
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
                    raise ValueError(f"SpecLimits.{name} must be a finite number; got {val!r}.")
        if self.lsl is not None and self.usl is not None and self.usl <= self.lsl:
            raise ValueError(f"SpecLimits.usl ({self.usl}) must be strictly greater than lsl ({self.lsl}).")


@dataclass(frozen=True)
class NelsonViolation:
    """Reproducible, evidence-linked Nelson rule violation record."""

    rule_id: int
    rule_name: str
    severity: str  # "CRITICAL_BLOCK" or "REVIEW_REQUIRED"
    evidence_row_ids: Tuple[str, ...]
    observation_timestamps: Tuple[str, ...]
    evaluated_window: Tuple[int, int]  # (start_index, end_index) inclusive 0-based
    applicable_threshold: str
    observed_statistic: str
    reference_center_line: float
    spec_reference: Dict[str, Optional[float]]
    evaluation_result: str


@dataclass(frozen=True)
class IMRControlSummary:
    """Individuals and Moving-Range (I-MR) control chart statistics."""

    chart_type: str  # "I-MR" (authoritative for individual sequential observations)
    n_observations: int
    center_line_x_bar: float
    mr_bar: float
    sigma_within: float
    sigma_within_method: str
    ucl_i: float
    lcl_i: float
    ucl_mr: float
    lcl_mr: float
    sigma_overall_s: float
    sigma_overall_method: str
    zero_variance: bool


@dataclass(frozen=True)
class CapabilitySummary:
    """Process capability & performance summary strictly separated from control stability."""

    capability_classification: str  # "validated_capability" | "descriptive_only_unstable" | "underpowered_sample" | "indeterminate_zero_variance"
    cp: Optional[float]
    cpk: Optional[float]
    pp: Optional[float]
    ppk: Optional[float]
    estimation_method_cp_cpk: str
    estimation_method_pp_ppk: str
    sample_size_adequate: bool
    process_stable: bool
    out_of_spec_row_ids: Tuple[str, ...]
    assumptions_note: str


@dataclass(frozen=True)
class SPCBatchResult:
    """Complete deterministic SPC batch evaluation output."""

    module_version: str
    policy_profile_id: str
    parameter_name: str
    unit: str
    input_digest_sha256: str
    gate_status: str  # "PASS" | "REVIEW_REQUIRED" | "CRITICAL_BLOCK"
    is_stable: bool
    control_summary: IMRControlSummary
    capability_summary: CapabilitySummary
    nelson_violations: Tuple[NelsonViolation, ...]
    observations: Tuple[BatchObservation, ...]
    findings: Tuple[Dict[str, Any], ...]
    advisory_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def _parse_iso_timestamp(ts: str, row_id: str, line_no: int) -> datetime:
    if not isinstance(ts, str) or not ts.strip():
        raise ValueError(f"Row '{row_id}' (line {line_no}) has a missing or blank timestamp.")
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Row '{row_id}' (line {line_no}) has invalid ISO-8601 timestamp '{ts}'.") from exc


def _parse_finite_float(raw: str, row_id: str, line_no: int) -> float:
    if raw is None or not str(raw).strip():
        raise ValueError(f"Row '{row_id}' (line {line_no}) has a missing measurement value.")
    txt = str(raw).strip()
    if txt.lower() in ("true", "false"):
        raise ValueError(f"Row '{row_id}' (line {line_no}) has boolean measurement value '{raw}'.")
    try:
        val = float(txt)
    except ValueError as exc:
        raise ValueError(f"Row '{row_id}' (line {line_no}) has non-numeric measurement value '{raw}'.") from exc
    if not math.isfinite(val):
        raise ValueError(f"Row '{row_id}' (line {line_no}) has non-finite measurement value '{raw}'.")
    return val


def parse_batch_csv(
    csv_text: str,
    expected_unit: str,
    *,
    require_monotonic_timestamps: bool = True,
) -> Tuple[Tuple[BatchObservation, ...], str]:
    """Parses and strictly validates a sequential batch CSV.

    Raises ValueError on:
      - empty CSV or missing header
      - duplicate header names (case-insensitive)
      - ambiguous column mappings (two distinct headers mapping to the same canonical field)
      - missing required columns (`row_id`, `timestamp`, `value`, `unit`)
      - unsupported unit or unit mismatch against `expected_unit`
      - missing, invalid, or non-monotonic timestamps
      - missing, boolean, non-numeric, or non-finite values
      - duplicate `row_id` values
    """
    if not isinstance(csv_text, str) or not csv_text.strip():
        raise ValueError("CSV payload is empty.")
    if expected_unit not in SUPPORTED_UNITS:
        raise ValueError(f"Unsupported expected_unit '{expected_unit}'. Supported: {SUPPORTED_UNITS}.")

    normalized_text = csv_text.replace("\r\n", "\n").replace("\r", "\n").strip()
    digest = hashlib.sha256(normalized_text.encode("utf-8")).hexdigest()

    reader = csv.reader(io.StringIO(normalized_text))
    try:
        raw_headers = next(reader)
    except StopIteration as exc:
        raise ValueError("CSV header row is missing.") from exc

    cleaned_headers = [h.strip() for h in raw_headers]
    lower_headers = [h.lower() for h in cleaned_headers]

    # Reject duplicate headers (exact or case-insensitive)
    seen_headers: Dict[str, int] = {}
    for idx, lh in enumerate(lower_headers):
        if not lh:
            raise ValueError(f"CSV header at column {idx} is blank.")
        if lh in seen_headers:
            raise ValueError(f"Duplicate CSV header '{cleaned_headers[idx]}' detected at columns {seen_headers[lh]} and {idx}.")
        seen_headers[lh] = idx

    # Resolve canonical column mapping and reject ambiguous mappings
    col_map: Dict[str, int] = {}
    for canonical, aliases in _COLUMN_ALIASES.items():
        matches = [(idx, cleaned_headers[idx]) for idx, lh in enumerate(lower_headers) if lh in aliases]
        if len(matches) > 1:
            matched_names = [m[1] for m in matches]
            raise ValueError(
                f"Ambiguous CSV column mapping for '{canonical}': multiple headers match ({matched_names})."
            )
        if len(matches) == 0:
            raise ValueError(
                f"Required CSV column '{canonical}' is missing (accepted aliases: {aliases})."
            )
        col_map[canonical] = matches[0][0]

    observations: List[BatchObservation] = []
    seen_row_ids: set[str] = set()
    prev_dt: Optional[datetime] = None

    for line_no, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        if len(row) != len(cleaned_headers):
            raise ValueError(
                f"Malformed CSV at line {line_no}: expected {len(cleaned_headers)} columns, got {len(row)}."
            )
        row_id = row[col_map["row_id"]].strip()
        if not row_id:
            raise ValueError(f"Missing row_id at CSV line {line_no}.")
        if row_id in seen_row_ids:
            raise ValueError(f"Duplicate row_id '{row_id}' at CSV line {line_no}.")
        seen_row_ids.add(row_id)

        ts_str = row[col_map["timestamp"]].strip()
        dt = _parse_iso_timestamp(ts_str, row_id, line_no)
        if require_monotonic_timestamps and prev_dt is not None:
            if dt < prev_dt:
                raise ValueError(
                    f"Non-monotonic timestamp at row '{row_id}' (line {line_no}): '{ts_str}' precedes previous observation."
                )
        prev_dt = dt

        val = _parse_finite_float(row[col_map["value"]], row_id, line_no)

        unit = row[col_map["unit"]].strip()
        if unit not in SUPPORTED_UNITS:
            raise ValueError(f"Unsupported unit '{unit}' at row '{row_id}' (line {line_no}). Supported: {SUPPORTED_UNITS}.")
        if unit != expected_unit:
            raise ValueError(
                f"Unit mismatch at row '{row_id}' (line {line_no}): expected '{expected_unit}', got '{unit}'."
            )

        observations.append(
            BatchObservation(
                row_id=row_id,
                timestamp=ts_str,
                value=val,
                unit=unit,
                source_line_number=line_no,
            )
        )

    if len(observations) < 2:
        raise ValueError(f"Insufficient observations ({len(observations)}): at least 2 observations are required for I-MR SPC.")

    return tuple(observations), digest


def _evaluate_nelson_rules(
    observations: Sequence[BatchObservation],
    center: float,
    sigma: float,
    spec: SpecLimits,
    policy: SPCPolicyProfile,
) -> Tuple[NelsonViolation, ...]:
    """Evaluates configured Nelson Rules (1-8) with reproducible evidence attribution."""
    if sigma <= 0.0:
        return ()

    n = len(observations)
    vals = [o.value for o in observations]
    z = [(v - center) / sigma for v in vals]
    spec_ref = {"lsl": spec.lsl, "usl": spec.usl, "target": spec.target}
    violations: List[NelsonViolation] = []

    def _add(rule_id: int, name: str, start: int, end: int, threshold: str, observed: str) -> None:
        sev = "CRITICAL_BLOCK" if rule_id in policy.critical_nelson_rules else "REVIEW_REQUIRED"
        window_obs = observations[start : end + 1]
        violations.append(
            NelsonViolation(
                rule_id=rule_id,
                rule_name=name,
                severity=sev,
                evidence_row_ids=tuple(o.row_id for o in window_obs),
                observation_timestamps=tuple(o.timestamp for o in window_obs),
                evaluated_window=(start, end),
                applicable_threshold=threshold,
                observed_statistic=observed,
                reference_center_line=round(center, 6),
                spec_reference=spec_ref,
                evaluation_result="VIOLATION",
            )
        )

    # Rule 1: One point > 3 sigma from center line
    if 1 in policy.enabled_nelson_rules:
        for i in range(n):
            if abs(z[i]) > 3.0:
                _add(1, "Beyond 3-sigma control limit", i, i, "|z| > 3.0", f"|z|={abs(z[i]):.3f} (x={vals[i]:.4f})")

    # Rule 2: 9 consecutive points on the same side of center line
    if 2 in policy.enabled_nelson_rules and n >= 9:
        for i in range(8, n):
            w = z[i - 8 : i + 1]
            if all(v > 0.0 for v in w) or all(v < 0.0 for v in w):
                side = "above" if w[0] > 0.0 else "below"
                _add(2, "9 consecutive points on same side of center line", i - 8, i, "9 consecutive >0 or <0 sigma", f"9 consecutive {side} CL")

    # Rule 3: 6 consecutive points steadily increasing or decreasing
    if 3 in policy.enabled_nelson_rules and n >= 6:
        for i in range(5, n):
            w = vals[i - 5 : i + 1]
            inc = all(w[j + 1] > w[j] for j in range(5))
            dec = all(w[j + 1] < w[j] for j in range(5))
            if inc or dec:
                direction = "increasing" if inc else "decreasing"
                _add(3, "6 consecutive points trending monotonically", i - 5, i, "6 monotonic points", f"6 consecutive {direction} ({w[0]:.4f}->{w[-1]:.4f})")

    # Rule 4: 14 consecutive points alternating up and down
    if 4 in policy.enabled_nelson_rules and n >= 14:
        for i in range(13, n):
            w = vals[i - 13 : i + 1]
            diffs = [w[j + 1] - w[j] for j in range(13)]
            if all(d != 0.0 for d in diffs) and all(diffs[j] * diffs[j + 1] < 0.0 for j in range(12)):
                _add(4, "14 consecutive points alternating up and down", i - 13, i, "14 alternating points", "13 consecutive sign reversals")

    # Rule 5: 2 out of 3 consecutive points > 2 sigma on same side
    if 5 in policy.enabled_nelson_rules and n >= 3:
        for i in range(2, n):
            w = z[i - 2 : i + 1]
            pos = sum(1 for v in w if v > 2.0)
            neg = sum(1 for v in w if v < -2.0)
            if pos >= 2 or neg >= 2:
                side = "+2 sigma" if pos >= 2 else "-2 sigma"
                cnt = max(pos, neg)
                _add(5, "2 of 3 points beyond 2 sigma (same side)", i - 2, i, "2 of 3 > |2.0| sigma same side", f"{cnt}/3 beyond {side}")

    # Rule 6: 4 out of 5 consecutive points > 1 sigma on same side
    if 6 in policy.enabled_nelson_rules and n >= 5:
        for i in range(4, n):
            w = z[i - 4 : i + 1]
            pos = sum(1 for v in w if v > 1.0)
            neg = sum(1 for v in w if v < -1.0)
            if pos >= 4 or neg >= 4:
                side = "+1 sigma" if pos >= 4 else "-1 sigma"
                cnt = max(pos, neg)
                _add(6, "4 of 5 points beyond 1 sigma (same side)", i - 4, i, "4 of 5 > |1.0| sigma same side", f"{cnt}/5 beyond {side}")

    # Rule 7: 15 consecutive points within +/- 1 sigma (stratification)
    if 7 in policy.enabled_nelson_rules and n >= 15:
        for i in range(14, n):
            w = z[i - 14 : i + 1]
            if all(abs(v) < 1.0 for v in w):
                _add(7, "15 consecutive points within 1 sigma (stratification)", i - 14, i, "15 consecutive |z| < 1.0", f"max |z|={max(abs(v) for v in w):.3f}")

    # Rule 8: 8 consecutive points beyond +/- 1 sigma on either side (mixture)
    if 8 in policy.enabled_nelson_rules and n >= 8:
        for i in range(7, n):
            w = z[i - 7 : i + 1]
            if all(abs(v) > 1.0 for v in w):
                _add(8, "8 consecutive points beyond 1 sigma (mixture)", i - 7, i, "8 consecutive |z| > 1.0", f"min |z|={min(abs(v) for v in w):.3f}")

    return tuple(violations)


def _compute_capability_indices(
    mean: float,
    sigma: float,
    spec: SpecLimits,
) -> Tuple[Optional[float], Optional[float]]:
    if sigma <= 0.0:
        return None, None
    cp: Optional[float] = None
    if spec.lsl is not None and spec.usl is not None:
        cp = round((spec.usl - spec.lsl) / (6.0 * sigma), 4)
    sides: List[float] = []
    if spec.usl is not None:
        sides.append((spec.usl - mean) / (3.0 * sigma))
    if spec.lsl is not None:
        sides.append((mean - spec.lsl) / (3.0 * sigma))
    cpk = round(min(sides), 4) if sides else None
    return cp, cpk


def evaluate_spc_batch(
    csv_text: str,
    spec: SpecLimits,
    policy: Optional[SPCPolicyProfile] = None,
) -> SPCBatchResult:
    """Evaluates a sequential CSV batch using I-MR control charts, Nelson Rules, and Cp/Cpk/Pp/Ppk."""
    active_policy = policy if policy is not None else default_spc_policy()
    observations, digest = parse_batch_csv(
        csv_text,
        expected_unit=spec.unit,
        require_monotonic_timestamps=active_policy.require_monotonic_timestamps,
    )

    n = len(observations)
    vals = [o.value for o in observations]
    x_bar = sum(vals) / n
    mrs = [abs(vals[i] - vals[i - 1]) for i in range(1, n)]
    mr_bar = sum(mrs) / len(mrs)
    sigma_within = mr_bar / D2_MOVING_RANGE_N2

    ss = sum((v - x_bar) ** 2 for v in vals)
    sigma_overall = math.sqrt(ss / (n - 1)) if n > 1 else 0.0
    zero_variance = (sigma_within == 0.0 or sigma_overall == 0.0)

    ucl_i = x_bar + 3.0 * sigma_within
    lcl_i = x_bar - 3.0 * sigma_within
    ucl_mr = D4_MOVING_RANGE_N2 * mr_bar

    control_summary = IMRControlSummary(
        chart_type="I-MR",
        n_observations=n,
        center_line_x_bar=round(x_bar, 6),
        mr_bar=round(mr_bar, 6),
        sigma_within=round(sigma_within, 6),
        sigma_within_method="MR_bar / d2 (d2=1.128 for n=2 individual moving ranges)",
        ucl_i=round(ucl_i, 6),
        lcl_i=round(lcl_i, 6),
        ucl_mr=round(ucl_mr, 6),
        lcl_mr=0.0,
        sigma_overall_s=round(sigma_overall, 6),
        sigma_overall_method="sample standard deviation s = sqrt(sum((x_i - x_bar)^2) / (n - 1))",
        zero_variance=zero_variance,
    )

    # 1. Check process stability FIRST (control chart + Nelson Rules)
    nelson_violations = _evaluate_nelson_rules(observations, x_bar, sigma_within, spec, active_policy)
    is_stable = (not zero_variance) and (n >= active_policy.min_sample_size_control) and (len(nelson_violations) == 0)

    # 2. Check specification conformance (independent from control limits)
    oos_rows = tuple(
        o.row_id
        for o in observations
        if (spec.usl is not None and o.value > spec.usl) or (spec.lsl is not None and o.value < spec.lsl)
    )

    # 3. Compute descriptive Cp/Cpk and Pp/Ppk, explicitly classifying statistical validity
    cp, cpk = _compute_capability_indices(x_bar, sigma_within, spec)
    pp, ppk = _compute_capability_indices(x_bar, sigma_overall, spec)
    sample_adequate = n >= active_policy.min_sample_size_capability

    if zero_variance:
        cap_class = "indeterminate_zero_variance"
        assumptions = (
            "Zero observed variance (sigma_within=0 or sigma_overall=0). Check gauge resolution, "
            "frozen sensor telemetry, or stuck PLC historian feed before interpreting capability."
        )
    elif not is_stable:
        cap_class = "descriptive_only_unstable"
        assumptions = (
            "Process is NOT in statistical control (Nelson-rule violations or insufficient control history). "
            "Cp/Cpk and Pp/Ppk are descriptive estimates only and MUST NOT be used as a buyoff conclusion."
        )
    elif not sample_adequate:
        cap_class = "underpowered_sample"
        assumptions = (
            f"Sample size n={n} is below policy minimum ({active_policy.min_sample_size_capability}) for validated "
            "capability buyoff. Cp/Cpk and Pp/Ppk are preliminary descriptive estimates only."
        )
    else:
        cap_class = "validated_capability"
        assumptions = (
            f"I-MR stability verified (n={n} >= {active_policy.min_sample_size_capability}, 0 Nelson violations). "
            "Cp/Cpk estimated via MR_bar/1.128; Pp/Ppk via sample s. Subject to normality and measurement-system assumptions."
        )

    capability_summary = CapabilitySummary(
        capability_classification=cap_class,
        cp=cp,
        cpk=cpk,
        pp=pp,
        ppk=ppk,
        estimation_method_cp_cpk="Cp/Cpk using sigma_within = MR_bar / 1.128",
        estimation_method_pp_ppk="Pp/Ppk using overall sample std s (ddof=1)",
        sample_size_adequate=sample_adequate,
        process_stable=is_stable,
        out_of_spec_row_ids=oos_rows,
        assumptions_note=assumptions,
    )

    # 4. Derive deterministic findings & 3-state gate status
    findings: List[Dict[str, Any]] = []
    gate_status = "PASS"

    def _escalate(target: str) -> None:
        nonlocal gate_status
        order = {"PASS": 0, "REVIEW_REQUIRED": 1, "CRITICAL_BLOCK": 2}
        if order[target] > order[gate_status]:
            gate_status = target

    if zero_variance:
        _escalate("CRITICAL_BLOCK")
        findings.append(
            {
                "code": "spc_zero_variance_sensor_suspect",
                "status": "CRITICAL_BLOCK",
                "message": "Zero variance detected across batch observations; suspect frozen sensor or inadequate gauge resolution.",
                "evidence_refs": [o.row_id for o in observations[:5]],
            }
        )

    if oos_rows:
        _escalate("CRITICAL_BLOCK")
        findings.append(
            {
                "code": "spc_out_of_specification",
                "status": "CRITICAL_BLOCK",
                "message": f"{len(oos_rows)} observation(s) exceed engineering specification limits (LSL={spec.lsl}, USL={spec.usl} {spec.unit}).",
                "evidence_refs": list(oos_rows),
            }
        )

    if n < active_policy.min_sample_size_control:
        _escalate("REVIEW_REQUIRED")
        findings.append(
            {
                "code": "spc_insufficient_control_sample",
                "status": "REVIEW_REQUIRED",
                "message": f"Only {n} observations provided (minimum {active_policy.min_sample_size_control} required for I-MR control stability).",
                "evidence_refs": [o.row_id for o in observations],
            }
        )
    elif not sample_adequate:
        _escalate("REVIEW_REQUIRED")
        findings.append(
            {
                "code": "spc_underpowered_capability_sample",
                "status": "REVIEW_REQUIRED",
                "message": f"Sample size n={n} is below capability buyoff minimum ({active_policy.min_sample_size_capability}); capability is descriptive only.",
                "evidence_refs": [observations[0].row_id, observations[-1].row_id],
            }
        )

    if nelson_violations:
        has_critical_rule = any(v.severity == "CRITICAL_BLOCK" for v in nelson_violations)
        v_status = "CRITICAL_BLOCK" if has_critical_rule else "REVIEW_REQUIRED"
        _escalate(v_status)
        rule_ids = sorted({v.rule_id for v in nelson_violations})
        ref_ids = sorted({rid for v in nelson_violations for rid in v.evidence_row_ids})
        findings.append(
            {
                "code": "spc_process_unstable_nelson_violations",
                "status": v_status,
                "message": (
                    f"Process unstable: {len(nelson_violations)} Nelson-rule violation(s) triggered "
                    f"(rules {rule_ids}). Descriptive Cpk={cpk} cannot be used as buyoff proof."
                ),
                "evidence_refs": ref_ids,
            }
        )

    if cpk is not None and not zero_variance:
        if cpk < active_policy.cpk_review_min:
            _escalate("CRITICAL_BLOCK")
            findings.append(
                {
                    "code": "spc_cpk_below_critical_floor",
                    "status": "CRITICAL_BLOCK",
                    "message": f"Estimated Cpk={cpk:.4f} is below critical floor ({active_policy.cpk_review_min}).",
                    "evidence_refs": [observations[0].row_id, observations[-1].row_id],
                }
            )
        elif cpk < active_policy.cpk_pass_min:
            _escalate("REVIEW_REQUIRED")
            findings.append(
                {
                    "code": "spc_cpk_below_pass_target",
                    "status": "REVIEW_REQUIRED",
                    "message": f"Estimated Cpk={cpk:.4f} is below pass target ({active_policy.cpk_pass_min}).",
                    "evidence_refs": [observations[0].row_id, observations[-1].row_id],
                }
            )

    return SPCBatchResult(
        module_version=MODULE_VERSION,
        policy_profile_id=active_policy.policy_profile_id,
        parameter_name=spec.parameter_name,
        unit=spec.unit,
        input_digest_sha256=digest,
        gate_status=gate_status,
        is_stable=is_stable,
        control_summary=control_summary,
        capability_summary=capability_summary,
        nelson_violations=nelson_violations,
        observations=observations,
        findings=tuple(findings),
        advisory_only=True,
    )
