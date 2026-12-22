"""Metrology Uncertainty, AIAG MSA Gage R&R, and Capability Confidence Intervals (Stage 5 + 7A).

Pure Python 3 standard-library deterministic metrology & statistical uncertainty engine:
  1. `evaluate_gage_rr`: AIAG MSA 4th Edition Average-and-Range Gage R&R using an
     authoritative Tippett / ASTM E2587 / AIAG d2 constants table (supported subgroup
     sizes k = 2..25; unsupported subgroup sizes fail closed with ValueError—zero
     silent extrapolation). Explicitly distinguishes `%Tolerance` and `%Study Variation`
     acceptance policies via separate gate statuses and configurable `acceptance_basis`.
  2. `compute_capability_confidence_intervals`: Two-sided 95% confidence intervals for
     Cp (exact chi-square via Wilson-Hilferty cube-root transform), Cpk (Bissell /
     Zhang-Stenback-Wardrop), and Ppk.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

METROLOGY_MODULE_VERSION = "metrology_uncertainty.v1.3.0"

# Authoritative ASTM E2587 / AIAG MSA / Tippett d2 constants for k = 2..25
AUTHORITATIVE_D2_TABLE: Dict[int, float] = {
    2: 1.128,
    3: 1.693,
    4: 2.059,
    5: 2.326,
    6: 2.534,
    7: 2.704,
    8: 2.847,
    9: 2.970,
    10: 3.078,
    11: 3.173,
    12: 3.258,
    13: 3.336,
    14: 3.407,
    15: 3.472,
    16: 3.532,
    17: 3.588,
    18: 3.640,
    19: 3.689,
    20: 3.735,
    21: 3.778,
    22: 3.819,
    23: 3.858,
    24: 3.895,
    25: 3.931,
}

MIN_SUPPORTED_SUBGROUP = 2
MAX_SUPPORTED_SUBGROUP = 25
VALID_ACCEPTANCE_BASES: Tuple[str, ...] = ("tolerance", "study_variation", "both")


def d2_constant(k: int) -> float:
    """Returns authoritative ASTM E2587 / AIAG d2 constant for k in 2..25; fails closed otherwise."""
    if isinstance(k, bool) or not isinstance(k, int):
        raise ValueError(f"Subgroup size k must be an integer, got {k!r}.")
    if k not in AUTHORITATIVE_D2_TABLE:
        raise ValueError(
            f"Unsupported subgroup size k={k}. Authoritative d2 table supports "
            f"{MIN_SUPPORTED_SUBGROUP} <= k <= {MAX_SUPPORTED_SUBGROUP}; silent extrapolation is prohibited."
        )
    return AUTHORITATIVE_D2_TABLE[k]


# Authoritative AIAG MSA 4th Edition Table C (Duncan) d2* constants for g=1 single range (m=2..25)
# Used for Appraiser Variation (K2 = 1/d2*(1, n_ops)) and Part Variation (K3 = 1/d2*(1, n_parts)).
AUTHORITATIVE_D2_STAR_G1_TABLE: Dict[int, float] = {
    2: 1.41421,
    3: 1.91155,
    4: 2.23887,
    5: 2.48124,
    6: 2.67253,
    7: 2.82981,
    8: 2.96288,
    9: 3.07794,
    10: 3.17905,
    11: 3.26909,
    12: 3.35016,
    13: 3.42378,
    14: 3.49116,
    15: 3.55327,
    16: 3.61085,
    17: 3.66451,
    18: 3.71474,
    19: 3.76194,
    20: 3.80646,
    21: 3.84857,
    22: 3.88852,
    23: 3.92652,
    24: 3.96276,
    25: 3.99776,
}


def d2_star_g1_constant(k: int) -> float:
    """Returns AIAG MSA 4th Ed. Table C d2* constant for g=1 subgroup (k in 2..25); fails closed otherwise."""
    if isinstance(k, bool) or not isinstance(k, int):
        raise ValueError(f"Subgroup size k must be an integer, got {k!r}.")
    if k not in AUTHORITATIVE_D2_STAR_G1_TABLE:
        raise ValueError(
            f"Unsupported subgroup size k={k}. Authoritative AIAG d2* (g=1) table supports "
            f"{MIN_SUPPORTED_SUBGROUP} <= k <= {MAX_SUPPORTED_SUBGROUP}; silent extrapolation is prohibited."
        )
    return AUTHORITATIVE_D2_STAR_G1_TABLE[k]


def _check_finite(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise ValueError(f"{label} must be a finite numeric value, got {val!r}.")
    return float(val)


def _regularized_gamma_p(a: float, x: float) -> float:
    """Regularized lower incomplete gamma P(a, x) = gamma(a, x) / Gamma(a) (exact stdlib series/CF)."""
    if x <= 0.0:
        return 0.0
    log_pref = a * math.log(x) - x - math.lgamma(a)
    if x < a + 1.0:
        ap = a
        term = 1.0 / a
        total = term
        for _ in range(500):
            ap += 1.0
            term *= x / ap
            total += term
            if abs(term) <= abs(total) * 1e-14:
                break
        return min(1.0, max(0.0, total * math.exp(log_pref)))
    fpmin = 1e-300
    b = x + 1.0 - a
    c = 1.0 / fpmin
    d = 1.0 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2.0
        d = an * d + b
        if abs(d) < fpmin:
            d = fpmin
        c = b + an / c
        if abs(c) < fpmin:
            c = fpmin
        d = 1.0 / d
        delta = d * c
        h *= delta
        if abs(delta - 1.0) <= 1e-14:
            break
    q = math.exp(log_pref) * h
    return min(1.0, max(0.0, 1.0 - q))


def exact_chi2_quantile(df: int, p: float) -> float:
    """Exact chi-square quantile via regularized incomplete gamma inversion (bisection to 1e-12)."""
    if isinstance(df, bool) or not isinstance(df, int) or df < 1:
        raise ValueError("df must be an integer >= 1.")
    if not (0.0 < p < 1.0):
        raise ValueError("p must be strictly between 0 and 1.")
    a = 0.5 * df
    lo = 0.0
    hi = max(df + 10.0 * math.sqrt(2.0 * df), 50.0)
    while _regularized_gamma_p(a, 0.5 * hi) < p:
        hi *= 2.0
    for _ in range(120):
        mid = 0.5 * (lo + hi)
        cdf = _regularized_gamma_p(a, 0.5 * mid)
        if abs(cdf - p) < 1e-12 or (hi - lo) <= 1e-12 * max(1.0, mid):
            return mid
        if cdf < p:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def _evaluate_pct_metric(pct_val: float, pass_max: float, block_gt: float) -> str:
    if pct_val > block_gt:
        return "CRITICAL_BLOCK"
    if pct_val >= pass_max:
        return "REVIEW_REQUIRED"
    return "PASS"


_GATE_ORDER = {"PASS": 0, "REVIEW_REQUIRED": 1, "CRITICAL_BLOCK": 2}


def _worst_gate(a: str, b: str) -> str:
    return a if _GATE_ORDER[a] >= _GATE_ORDER[b] else b


@dataclass(frozen=True)
class GageRRResult:
    """Auditable AIAG MSA Gage R&R evaluation result with separated %Tolerance and %Study Variation gates."""

    module_version: str
    parameter_name: str
    unit: str
    n_operators: int
    n_parts: int
    n_trials: int
    tolerance: float
    acceptance_basis: str  # "tolerance" | "study_variation" | "both"
    sigma_ev_repeatability: float
    sigma_av_reproducibility: float
    sigma_grr: float
    sigma_pv_part_variation: float
    sigma_tv_total_variation: float
    pct_grr_study_variation: float
    pct_grr_tolerance: float
    ndc: int
    tolerance_gate_status: str
    study_variation_gate_status: str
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
    acceptance_basis: str = "tolerance",
    pass_max_pct_tol: float = 10.0,
    block_gt_pct_tol: float = 30.0,
    pass_max_pct_sv: float = 10.0,
    block_gt_pct_sv: float = 30.0,
    min_ndc: int = 5,
) -> GageRRResult:
    """Evaluates a balanced AIAG MSA Gage R&R study using authoritative d2 constants (2 <= k <= 25)."""
    tol = _check_finite(tolerance, "tolerance")
    if tol <= 0.0:
        raise ValueError("tolerance (USL - LSL) must be strictly positive.")
    if acceptance_basis not in VALID_ACCEPTANCE_BASES:
        raise ValueError(f"Unsupported acceptance_basis '{acceptance_basis}'. Valid: {VALID_ACCEPTANCE_BASES}.")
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

    # Validate authoritative d2 bounds up front (fail closed if > 25)
    d2_trials = d2_constant(n_trials)
    d2_ops = d2_star_g1_constant(n_ops)
    d2_parts = d2_star_g1_constant(n_parts)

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

    # 1. Repeatability (EV)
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
    sigma_ev = r_double_bar / d2_trials

    # 2. Reproducibility (AV)
    x_diff = max(op_means) - min(op_means)
    av_term = (x_diff / d2_ops) ** 2 - (sigma_ev ** 2) / (n_parts * n_trials)
    sigma_av = math.sqrt(max(0.0, av_term))

    # 3. Part Variation (PV)
    part_means: List[float] = []
    for p_idx in range(n_parts):
        vals = [v for op in operators for v in cleaned[op][p_idx]]
        part_means.append(sum(vals) / len(vals))
    r_p = max(part_means) - min(part_means)
    sigma_pv = r_p / d2_parts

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
            acceptance_basis=acceptance_basis,
            sigma_ev_repeatability=0.0,
            sigma_av_reproducibility=0.0,
            sigma_grr=0.0,
            sigma_pv_part_variation=0.0,
            sigma_tv_total_variation=0.0,
            pct_grr_study_variation=100.0,
            pct_grr_tolerance=100.0,
            ndc=0,
            tolerance_gate_status="CRITICAL_BLOCK",
            study_variation_gate_status="CRITICAL_BLOCK",
            gate_status="CRITICAL_BLOCK",
            findings=tuple(findings),
            advisory_only=True,
        )

    pct_grr_sv = 100.0 * (sigma_grr / sigma_tv)
    pct_grr_tol = 100.0 * ((6.0 * sigma_grr) / tol)
    ndc = 999 if sigma_grr == 0.0 else max(1, int(math.floor(1.41 * (sigma_pv / sigma_grr))))

    tol_gate = _evaluate_pct_metric(pct_grr_tol, pass_max_pct_tol, block_gt_pct_tol)
    sv_gate = _evaluate_pct_metric(pct_grr_sv, pass_max_pct_sv, block_gt_pct_sv)

    if acceptance_basis == "tolerance":
        gate_status = tol_gate
    elif acceptance_basis == "study_variation":
        gate_status = sv_gate
    else:
        gate_status = _worst_gate(tol_gate, sv_gate)

    if tol_gate == "CRITICAL_BLOCK":
        findings.append(
            {
                "code": "msa_grr_exceeds_30pct_tolerance",
                "status": "CRITICAL_BLOCK",
                "message": (
                    f"Gage R&R consumes {pct_grr_tol:.2f}% of tolerance (>{block_gt_pct_tol:.1f}% limit); "
                    "measurement system is unacceptable for specification conformance."
                ),
            }
        )
    elif tol_gate == "REVIEW_REQUIRED":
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

    if sv_gate == "CRITICAL_BLOCK" and acceptance_basis in ("study_variation", "both"):
        findings.append(
            {
                "code": "msa_grr_exceeds_30pct_study_variation",
                "status": "CRITICAL_BLOCK",
                "message": (
                    f"Gage R&R is {pct_grr_sv:.2f}% of Study Variation (>{block_gt_pct_sv:.1f}% limit); "
                    "measurement system cannot reliably resolve process variation."
                ),
            }
        )
    elif sv_gate == "REVIEW_REQUIRED" and acceptance_basis in ("study_variation", "both"):
        findings.append(
            {
                "code": "msa_grr_marginal_study_variation",
                "status": "REVIEW_REQUIRED",
                "message": (
                    f"Gage R&R is {pct_grr_sv:.2f}% of Study Variation "
                    f"(marginal {pass_max_pct_sv:.1f}%-{block_gt_pct_sv:.1f}% band)."
                ),
            }
        )

    if ndc < min_ndc:
        gate_status = _worst_gate(gate_status, "REVIEW_REQUIRED")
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
        acceptance_basis=acceptance_basis,
        sigma_ev_repeatability=round(sigma_ev, 6),
        sigma_av_reproducibility=round(sigma_av, 6),
        sigma_grr=round(sigma_grr, 6),
        sigma_pv_part_variation=round(sigma_pv, 6),
        sigma_tv_total_variation=round(sigma_tv, 6),
        pct_grr_study_variation=round(pct_grr_sv, 3),
        pct_grr_tolerance=round(pct_grr_tol, 3),
        ndc=ndc,
        tolerance_gate_status=tol_gate,
        study_variation_gate_status=sv_gate,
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
    cp_point: Optional[float]
    cp_lcl_95: Optional[float]
    cp_ucl_95: Optional[float]
    cpk_point: float
    cpk_lcl_95: float
    cpk_ucl_95: float
    ppk_point: Optional[float]
    ppk_lcl_95: Optional[float]
    ppk_ucl_95: Optional[float]
    policy_min_cpk: float
    lcl_meets_policy: bool
    gate_status: str  # "PASS" | "REVIEW_REQUIRED" | "CRITICAL_BLOCK"
    note: str
    advisory_only: bool = True

    @property
    def cp_lcl(self) -> Optional[float]:
        return self.cp_lcl_95

    @property
    def cp_ucl(self) -> Optional[float]:
        return self.cp_ucl_95

    @property
    def cpk_lcl(self) -> float:
        return self.cpk_lcl_95

    @property
    def cpk_ucl(self) -> float:
        return self.cpk_ucl_95

    @property
    def ppk_lcl(self) -> Optional[float]:
        return self.ppk_lcl_95

    @property
    def ppk_ucl(self) -> Optional[float]:
        return self.ppk_ucl_95

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d.update(
            {
                "cp_lcl": self.cp_lcl_95,
                "cp_ucl": self.cp_ucl_95,
                "cpk_lcl": self.cpk_lcl_95,
                "cpk_ucl": self.cpk_ucl_95,
                "ppk_lcl": self.ppk_lcl_95,
                "ppk_ucl": self.ppk_ucl_95,
            }
        )
        return d


def compute_capability_confidence_intervals(
    *,
    sample_size: int,
    cpk: float,
    cp: Optional[float] = None,
    ppk: Optional[float] = None,
    policy_min_cpk: float = 1.33,
    z_alpha_2: float = 1.959963984540054,
) -> CapabilityConfidenceReport:
    """Computes two-sided confidence intervals for Cp (exact chi-square inversion) and Cpk/Ppk (Bissell approximation)."""
    if isinstance(sample_size, bool) or not isinstance(sample_size, int) or sample_size < 2:
        raise ValueError("sample_size must be an integer >= 2.")
    cpk_val = _check_finite(cpk, "cpk")
    min_req = _check_finite(policy_min_cpk, "policy_min_cpk")
    z_val = _check_finite(z_alpha_2, "z_alpha_2")
    if min_req <= 0.0:
        raise ValueError("policy_min_cpk must be > 0.")
    if z_val <= 0.0:
        raise ValueError("z_alpha_2 must be > 0.")

    conf_exact = math.erf(z_val / math.sqrt(2.0))
    alpha_half = max(1e-12, 0.5 * (1.0 - conf_exact))
    conf_pct = conf_exact * 100.0

    def _bissell_bounds(est: float) -> Tuple[float, float]:
        se = math.sqrt((1.0 / (9.0 * sample_size)) + (est ** 2) / (2.0 * (sample_size - 1)))
        return (est - z_val * se, est + z_val * se)

    cp_val: Optional[float] = None
    cp_lcl: Optional[float] = None
    cp_ucl: Optional[float] = None
    if cp is not None:
        cp_val = _check_finite(cp, "cp")
        df = sample_size - 1
        chi2_lo = exact_chi2_quantile(df, alpha_half)
        chi2_hi = exact_chi2_quantile(df, 1.0 - alpha_half)
        cp_lcl = cp_val * math.sqrt(chi2_lo / df)
        cp_ucl = cp_val * math.sqrt(chi2_hi / df)

    cpk_lcl, cpk_ucl = _bissell_bounds(cpk_val)
    ppk_lcl = ppk_ucl = None
    ppk_val: Optional[float] = None
    if ppk is not None:
        ppk_val = _check_finite(ppk, "ppk")
        ppk_lcl, ppk_ucl = _bissell_bounds(ppk_val)

    lcl_ok = cpk_lcl >= min_req
    if cpk_val < min_req:
        gate_status = "CRITICAL_BLOCK"
        note = f"Point estimate Cpk={cpk_val:.3f} is below policy minimum {min_req:.2f}."
    elif not lcl_ok:
        gate_status = "REVIEW_REQUIRED"
        note = (
            f"Point estimate Cpk={cpk_val:.3f} meets {min_req:.2f}, but {conf_pct:.1f}% lower confidence bound "
            f"Cpk_LCL={cpk_lcl:.3f} falls below {min_req:.2f} at n={sample_size}; increase sample size."
        )
    else:
        gate_status = "PASS"
        note = (
            f"Both point estimate Cpk={cpk_val:.3f} and {conf_pct:.1f}% lower bound Cpk_LCL={cpk_lcl:.3f} "
            f"exceed policy minimum {min_req:.2f}."
        )

    return CapabilityConfidenceReport(
        module_version=METROLOGY_MODULE_VERSION,
        sample_size=sample_size,
        confidence_level=round(conf_exact, 6),
        cp_point=round(cp_val, 4) if cp_val is not None else None,
        cp_lcl_95=round(cp_lcl, 4) if cp_lcl is not None else None,
        cp_ucl_95=round(cp_ucl, 4) if cp_ucl is not None else None,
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
