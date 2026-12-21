"""Metrology Uncertainty, AIAG MSA Gage R&R, and Capability Confidence Intervals (Stage 5).

Pure Python 3 standard-library deterministic metrology & statistical uncertainty engine:
  1. `evaluate_gage_rr`: AIAG MSA 4th Edition Average-and-Range Gage R&R computing
     Repeatability (EV), Reproducibility (AV), Part Variation (PV), Total GRR,
     %Study Variation, %Tolerance, and Number of Distinct Categories (`ndc`).
     Enforces 3-state gate:
       - `PASS`: %GRR_tolerance < 10.0% AND ndc >= 5
       - `REVIEW_REQUIRED`: 10.0% <= %GRR_tolerance <= 30.0% OR ndc < 5
       - `CRITICAL_BLOCK`: %GRR_tolerance > 30.0% OR zero-resolution gauge (EV == 0 & PV == 0)
  2. `compute_capability_confidence_intervals`: Two-sided 95% confidence intervals for
     Cp, Cpk (Bissell / Zhang-Stenback-Wardrop), and Ppk so commissioning reviews do not
     blindly trust point estimates on small sample sizes.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple

METROLOGY_MODULE_VERSION = "metrology_uncertainty.v1.0.0"

# Standard AIAG MSA d2* constants for range-based standard deviation estimation (m >= 15 / asymptotic)
_D2_TABLE: Dict[int, float] = {
    2: 1.128,
    3: 1.693,
    4: 2.059,
    5: 2.326,
    6: 2.534,
    7: 2.704,
    8: 2.847,
    9: 2.970,
    10: 3.078,
}


def _d2_for(k: int) -> float:
    if k in _D2_TABLE:
        return _D2_TABLE[k]
    if k > 10:
        # Smooth asymptotic approximation for k > 10
        return 3.078 + 0.08 * math.log(k / 10.0 + 1.0)
    raise ValueError(f"Subgroup size k must be >= 2, got {k}.")


def _check_finite(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise ValueError(f"{label} must be a finite numeric value, got {val!r}.")
    return float(val)


@dataclass(frozen=True)
class GageRRResult:
    """Auditable AIAG MSA Gage R&R evaluation result."""

    module_version: str
    parameter_name: str
    unit: str
    n_operators: int
    n_parts: int
    n_trials: int
    tolerance: float
    sigma_ev_repeatability: float
    sigma_av_reproducibility: float
    sigma_grr: float
    sigma_pv_part_variation: float
    sigma_tv_total_variation: float
    pct_grr_study_variation: float
    pct_grr_tolerance: float
    ndc: int
    gate_status: str  # "PASS" | "REVIEW_REQUIRED" | "CRITICAL_BLOCK"
    findings: Tuple[Dict[str, Any], ...]
    advisory_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def evaluate_gage_rr(
    measurements: Mapping[str, Sequence[Sequence[float]]],
    *,
    parameter_name: str,
    unit: str,
    tolerance: float,
    pass_max_pct_tol: float = 10.0,
    block_gt_pct_tol: float = 30.0,
    min_ndc: int = 5,
) -> GageRRResult:
    """Evaluates a balanced AIAG MSA Gage R&R study.

    `measurements` maps `operator_id -> [part_0_trials, part_1_trials, ...]`.
    """
    tol = _check_finite(tolerance, "tolerance")
    if tol <= 0.0:
        raise ValueError("tolerance (USL - LSL) must be strictly positive.")
    if not isinstance(measurements, Mapping) or len(measurements) < 2:
        raise ValueError("Gage R&R requires at least 2 operators.")

    operators = sorted(measurements.keys())
    n_ops = len(operators)
    n_parts = len(measurements[operators[0]])
    if n_parts < 2:
        raise ValueError("Gage R&R requires at least 2 parts.")
    n_trials = len(measurements[operators[0]][0])
    if n_trials < 2:
        raise ValueError("Gage R&R requires at least 2 repeat trials per part.")

    # Validate balanced design & finite measurements
    cleaned: Dict[str, List[List[float]]] = {}
    for op in operators:
        parts = measurements[op]
        if len(parts) != n_parts:
            raise ValueError(f"Unbalanced Gage R&R: operator '{op}' has {len(parts)} parts, expected {n_parts}.")
        op_parts: List[List[float]] = []
        for p_idx, trials in enumerate(parts):
            if len(trials) != n_trials:
                raise ValueError(
                    f"Unbalanced Gage R&R: operator '{op}' part {p_idx} has {len(trials)} trials, expected {n_trials}."
                )
            op_parts.append([_check_finite(v, f"{op}[part={p_idx}][trial={t}]") for t, v in enumerate(trials)])
        cleaned[op] = op_parts

    # 1. Repeatability (EV) from average range across all operator-part cells
    cell_ranges: List[float] = []
    op_means: List[float] = []
    for op in operators:
        op_vals: List[float] = []
        for p_idx in range(n_parts):
            tr = cleaned[op][p_idx]
            cell_ranges.append(max(tr) - min(tr))
            op_vals.extend(tr)
        op_means.append(sum(op_vals) / len(op_vals))

    r_double_bar = sum(cell_ranges) / len(cell_ranges)
    sigma_ev = r_double_bar / _d2_for(n_trials)

    # 2. Reproducibility (AV) from range of operator means
    x_diff = max(op_means) - min(op_means)
    av_term = (x_diff / _d2_for(n_ops)) ** 2 - (sigma_ev ** 2) / (n_parts * n_trials)
    sigma_av = math.sqrt(max(0.0, av_term))

    # 3. Part Variation (PV) from range of part means
    part_means: List[float] = []
    for p_idx in range(n_parts):
        vals = [v for op in operators for v in cleaned[op][p_idx]]
        part_means.append(sum(vals) / len(vals))
    r_p = max(part_means) - min(part_means)
    sigma_pv = r_p / _d2_for(n_parts)

    # 4. Total GRR, Total Variation, %StudyVar, %Tolerance, ndc
    sigma_grr = math.sqrt(sigma_ev ** 2 + sigma_av ** 2)
    sigma_tv = math.sqrt(sigma_grr ** 2 + sigma_pv ** 2)

    findings: List[Dict[str, Any]] = []
    if sigma_tv == 0.0:
        findings.append(
            {
                "code": "msa_zero_variation_gauge_fault",
                "status": "CRITICAL_BLOCK",
                "message": "Zero total variation across all operators, parts, and trials (frozen gauge or dead sensor).",
            }
        )
        return GageRRResult(
            module_version=METROLOGY_MODULE_VERSION,
            parameter_name=parameter_name,
            unit=unit,
            n_operators=n_ops,
            n_parts=n_parts,
            n_trials=n_trials,
            tolerance=tol,
            sigma_ev_repeatability=0.0,
            sigma_av_reproducibility=0.0,
            sigma_grr=0.0,
            sigma_pv_part_variation=0.0,
            sigma_tv_total_variation=0.0,
            pct_grr_study_variation=100.0,
            pct_grr_tolerance=100.0,
            ndc=0,
            gate_status="CRITICAL_BLOCK",
            findings=tuple(findings),
            advisory_only=True,
        )

    pct_grr_sv = 100.0 * (sigma_grr / sigma_tv)
    pct_grr_tol = 100.0 * ((6.0 * sigma_grr) / tol)
    ndc = 999 if sigma_grr == 0.0 else max(1, int(math.floor(1.41 * (sigma_pv / sigma_grr))))

    gate_status = "PASS"
    if pct_grr_tol > block_gt_pct_tol:
        gate_status = "CRITICAL_BLOCK"
        findings.append(
            {
                "code": "msa_grr_exceeds_30pct_tolerance",
                "status": "CRITICAL_BLOCK",
                "message": (
                    f"Gage R&R consumes {pct_grr_tol:.2f}% of tolerance (>{block_gt_pct_tol:.1f}% limit); "
                    "measurement system is unacceptable for SPC commissioning buyoff."
                ),
            }
        )
    elif pct_grr_tol >= pass_max_pct_tol:
        gate_status = "REVIEW_REQUIRED"
        findings.append(
            {
                "code": "msa_grr_marginal_10_to_30pct",
                "status": "REVIEW_REQUIRED",
                "message": (
                    f"Gage R&R consumes {pct_grr_tol:.2f}% of tolerance "
                    f"(marginal {pass_max_pct_tol:.1f}%-{block_gt_pct_tol:.1f}% band)."
                ),
            }
        )

    if ndc < min_ndc:
        if gate_status == "PASS":
            gate_status = "REVIEW_REQUIRED"
        findings.append(
            {
                "code": "msa_insufficient_ndc",
                "status": "REVIEW_REQUIRED",
                "message": f"Number of Distinct Categories ndc={ndc} is below AIAG minimum ({min_ndc}).",
            }
        )

    return GageRRResult(
        module_version=METROLOGY_MODULE_VERSION,
        parameter_name=parameter_name,
        unit=unit,
        n_operators=n_ops,
        n_parts=n_parts,
        n_trials=n_trials,
        tolerance=round(tol, 6),
        sigma_ev_repeatability=round(sigma_ev, 6),
        sigma_av_reproducibility=round(sigma_av, 6),
        sigma_grr=round(sigma_grr, 6),
        sigma_pv_part_variation=round(sigma_pv, 6),
        sigma_tv_total_variation=round(sigma_tv, 6),
        pct_grr_study_variation=round(pct_grr_sv, 3),
        pct_grr_tolerance=round(pct_grr_tol, 3),
        ndc=ndc,
        gate_status=gate_status,
        findings=tuple(findings),
        advisory_only=True,
    )


@dataclass(frozen=True)
class CapabilityConfidenceReport:
    """Two-sided 95% confidence intervals for Cp, Cpk, and Ppk."""

    module_version: str
    sample_size: int
    confidence_level: float
    cpk_point: float
    cpk_lcl_95: float
    cpk_ucl_95: float
    ppk_point: float | None
    ppk_lcl_95: float | None
    ppk_ucl_95: float | None
    policy_min_cpk: float
    lcl_meets_policy: bool
    gate_status: str  # "PASS" | "REVIEW_REQUIRED" | "CRITICAL_BLOCK"
    note: str
    advisory_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def compute_capability_confidence_intervals(
    *,
    sample_size: int,
    cpk: float,
    ppk: float | None = None,
    policy_min_cpk: float = 1.33,
    z_alpha_2: float = 1.959963984540054,
) -> CapabilityConfidenceReport:
    """Computes Bissell / Zhang-Stenback-Wardrop 95% two-sided confidence intervals for Cpk/Ppk."""
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 2:
        raise ValueError("sample_size must be an integer >= 2.")
    cpk_val = _check_finite(cpk, "cpk")
    min_req = _check_finite(policy_min_cpk, "policy_min_cpk")
    if min_req <= 0.0:
        raise ValueError("policy_min_cpk must be > 0.")

    def _ci_bounds(est: float) -> Tuple[float, float]:
        se = math.sqrt((1.0 / (9.0 * sample_size)) + (est ** 2) / (2.0 * (sample_size - 1)))
        return (est - z_alpha_2 * se, est + z_alpha_2 * se)

    cpk_lcl, cpk_ucl = _ci_bounds(cpk_val)
    ppk_lcl = ppk_ucl = None
    ppk_val: float | None = None
    if ppk is not None:
        ppk_val = _check_finite(ppk, "ppk")
        ppk_lcl, ppk_ucl = _ci_bounds(ppk_val)

    lcl_ok = cpk_lcl >= min_req
    if cpk_val < min_req:
        gate_status = "CRITICAL_BLOCK"
        note = f"Point estimate Cpk={cpk_val:.3f} is below policy minimum {min_req:.2f}."
    elif not lcl_ok:
        gate_status = "REVIEW_REQUIRED"
        note = (
            f"Point estimate Cpk={cpk_val:.3f} meets {min_req:.2f}, but 95% lower confidence bound "
            f"Cpk_LCL={cpk_lcl:.3f} falls below {min_req:.2f} at n={sample_size}; increase sample size."
        )
    else:
        gate_status = "PASS"
        note = (
            f"Both point estimate Cpk={cpk_val:.3f} and 95% lower bound Cpk_LCL={cpk_lcl:.3f} "
            f"exceed policy minimum {min_req:.2f}."
        )

    return CapabilityConfidenceReport(
        module_version=METROLOGY_MODULE_VERSION,
        sample_size=sample_size,
        confidence_level=0.95,
        cpk_point=round(cpk_val, 4),
        cpk_lcl_95=round(cpk_lcl, 4),
        cpk_ucl_95=round(cpk_ucl, 4),
        ppk_point=round(ppk_val, 4) if ppk_val is not None else None,
        ppk_lcl_95=round(ppk_lcl, 4) if ppk_lcl is not None else None,
        ppk_ucl_95=round(ppk_ucl, 4) if ppk_ucl is not None else None,
        policy_min_cpk=round(min_req, 4),
        lcl_meets_policy=lcl_ok,
        gate_status=gate_status,
        note=note,
        advisory_only=True,
    )
