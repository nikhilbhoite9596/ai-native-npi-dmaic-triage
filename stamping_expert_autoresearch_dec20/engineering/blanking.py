"""Stage 3A: Cold Coil-Fed Blanking Engineering Calculator (Advisory-Only).

Explicit Governing Equations & Units:
  1. Clearance normalization (mm & % of sheet thickness t):
       - If clearance_basis == "per_side":
           c_side = c_in
           c_total = 2 * c_in
       - If clearance_basis == "total_diametral":
           c_side = c_in / 2
           c_total = c_in
       - c_pct_side  = (c_side / t) * 100.0        [%]
       - c_pct_total = (c_total / t) * 100.0       [%]
  2. Effective shear strength tau_u [MPa = N/mm^2]:
       - If shear_strength_mpa provided: tau_u = shear_strength_mpa  ("measured")
       - Else:                           tau_u = k_tau(material_family) * UTS  ("estimated_from_uts")
  3. Estimated static blanking cutting force (flat punch, simultaneous cut):
       - F_cut_N   = L * t * tau_u                 [N]
       - F_cut_kN  = F_cut_N / 1000.0              [kN]
       - F_cut_tf  = F_cut_N / 9806.65             [metric tonnes-force]
       - F_cut_stf = F_cut_N / 8896.4432           [US short tons-force]
  4. Estimated static stripping force:
       - F_strip_kN  = k_s * F_cut_kN              [kN]  (same conversions to tf / stf)
  5. Estimated static required press force & static press capacity utilization:
       - F_req_kN    = (F_cut_kN + F_strip_kN) * SF    [kN]
       - U_press_pct = (F_req_kN / F_press_kN) * 100.0 [%]  (if F_press_kN provided)
       NOTE: Explicitly static flat-punch estimate; NOT verified dynamic peak press tonnage.
  6. Burr-to-thickness ratio:
       - burr_pct = (h_burr / t) * 100.0           [%]
  7. Normalized blank camber rate:
       - camber_mm_per_m = (delta_camber / L_meas) * 1000.0   [mm/m]
  8. Absolute & relative servo feed pitch error:
       - dp_abs_mm  = |p_actual - p_nom|                       [mm]
       - dp_rel_pct = (|p_actual - p_nom| / p_nom) * 100.0     [%]
  9. Material utilization (1-blank or multi-blank per pitch nesting) & scrap fraction:
       - A_strip      = W_coil * p_nom                         [mm^2]
       - mat_util_pct = ((N_blanks * A_blank) / A_strip) * 100.0 [%]
       - scrap_pct    = 100.0 - mat_util_pct                   [%]
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from core.schemas import (
    CalculationProvenance,
    EngineeringFinding,
    ThresholdSpec,
    require_bool,
    require_finite_number,
    require_positive_int,
)

BLANKING_MODULE_VERSION = "engineering.blanking@5.0.0"
BLANKING_PROFILE_VERSION = "blanking-v5.0-illustrative"

N_PER_KN = 1000.0
N_PER_METRIC_TF = 9806.65
N_PER_US_SHORT_TONF = 8896.4432

VALID_MATERIAL_FAMILIES = (
    "mild_steel",
    "hsla",
    "ahss_dp_cp",
    "ahss_uhss_1400plus",
    "aluminum_5xxx_6xxx",
)
VALID_CLEARANCE_BASES = ("per_side", "total_diametral")


@dataclass(frozen=True)
class BlankingThresholdProfile:
    """Configurable, transparently sourced threshold profile for cold blanking."""

    profile_version: str
    clearance_windows_per_side_pct: Dict[str, ThresholdSpec]
    default_shear_ratios_k: Dict[str, float]
    burr_max_pct: ThresholdSpec
    camber_max_mm_per_m: ThresholdSpec
    feed_pitch_max_abs_mm: ThresholdSpec
    feed_pitch_max_rel_pct: ThresholdSpec
    press_utilization_max_pct: ThresholdSpec
    material_utilization_warn_below_pct: ThresholdSpec
    high_strength_review_uts_mpa: float = 780.0


def default_blanking_profile() -> BlankingThresholdProfile:
    """Returns the default illustrative blanking threshold profile."""
    return BlankingThresholdProfile(
        profile_version=BLANKING_PROFILE_VERSION,
        clearance_windows_per_side_pct={
            "mild_steel": ThresholdSpec(
                name="clearance_per_side_mild_steel",
                unit="% of t",
                min_value=6.0,
                max_value=10.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Lower anchor ~6% per side cited in WorldAutoSteel AHSS Guidelines; full window illustrative default.",
            ),
            "hsla": ThresholdSpec(
                name="clearance_per_side_hsla",
                unit="% of t",
                min_value=8.0,
                max_value=12.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default; override with plant/die control plan.",
            ),
            "ahss_dp_cp": ThresholdSpec(
                name="clearance_per_side_ahss_dp_cp",
                unit="% of t",
                min_value=10.0,
                max_value=15.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default between mild steel (~6%) and >1400 MPa (16%+) WorldAutoSteel anchors.",
            ),
            "ahss_uhss_1400plus": ThresholdSpec(
                name="clearance_per_side_ahss_uhss_1400plus",
                unit="% of t",
                min_value=14.0,
                max_value=18.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="16%+ trend for >1400 MPa noted in WorldAutoSteel AHSS Guidelines; full window illustrative default.",
            ),
            "aluminum_5xxx_6xxx": ThresholdSpec(
                name="clearance_per_side_aluminum_5xxx_6xxx",
                unit="% of t",
                min_value=5.0,
                max_value=10.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default; validate per alloy temper and lubricant spec.",
            ),
        },
        default_shear_ratios_k={
            "mild_steel": 0.80,
            "hsla": 0.80,
            "ahss_dp_cp": 0.78,
            "ahss_uhss_1400plus": 0.75,
            "aluminum_5xxx_6xxx": 0.65,
        },
        burr_max_pct=ThresholdSpec(
            name="burr_max_pct_of_thickness",
            unit="% of t",
            max_value=5.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative default; validate against part-specific Class-A / edge-ductility drawing spec.",
        ),
        camber_max_mm_per_m=ThresholdSpec(
            name="camber_max_mm_per_m",
            unit="mm/m",
            max_value=1.5,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative default; validate against coil mill spec / die-pilot tolerance.",
        ),
        feed_pitch_max_abs_mm=ThresholdSpec(
            name="feed_pitch_max_abs_mm",
            unit="mm",
            max_value=0.25,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative default; validate against blanking-line servo roll-feed spec.",
        ),
        feed_pitch_max_rel_pct=ThresholdSpec(
            name="feed_pitch_max_rel_pct",
            unit="%",
            max_value=0.10,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative default; validate against blanking-line servo roll-feed spec.",
        ),
        press_utilization_max_pct=ThresholdSpec(
            name="press_utilization_max_pct",
            unit="%",
            max_value=85.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative static advisory limit; verify dynamic press force-stroke curve and energy.",
        ),
        material_utilization_warn_below_pct=ThresholdSpec(
            name="material_utilization_warn_below_pct",
            unit="%",
            warn_below=70.0,
            boundary_rule="strict_warn_below",
            validation_status="illustrative_default",
            source="Illustrative economic advisory threshold; never triggers a safety block.",
        ),
        high_strength_review_uts_mpa=780.0,
    )


@dataclass(frozen=True)
class BlankingInput:
    """Validated input contract for cold blanking evaluation."""

    material_family: str
    sheet_thickness_mm: float
    cut_perimeter_mm: float
    ultimate_tensile_mpa: float
    clearance_value_mm: float
    clearance_basis: str
    measured_burr_height_mm: float
    blank_camber_mm: float
    nominal_feed_pitch_mm: float
    actual_feed_pitch_mm: float
    coil_width_mm: float
    blank_area_mm2: float
    coil_edge_damage_detected: bool
    shear_strength_mpa: Optional[float] = None
    shear_ratio_k: Optional[float] = None
    camber_span_mm: float = 1000.0
    blanks_per_pitch: int = 1
    press_rated_capacity_kn: Optional[float] = None
    stripping_factor: float = 0.10
    safety_factor: float = 1.25


@dataclass(frozen=True)
class BlankingResult:
    """Structured advisory output with full metrics, unit conversions, findings, and provenance."""

    status: str  # "PASS", "WARN", "FAIL"
    metrics: Dict[str, Any]
    findings: List[EngineeringFinding]
    provenance: CalculationProvenance


def _validate_inputs(inp: BlankingInput, profile: BlankingThresholdProfile) -> Tuple[float, float, float, str]:
    """Performs strict type, finiteness, and physical-domain validation; returns normalized values."""
    if not isinstance(inp.material_family, str) or inp.material_family not in VALID_MATERIAL_FAMILIES:
        raise ValueError(f"material_family must be one of {VALID_MATERIAL_FAMILIES}; got {inp.material_family!r}.")
    if not isinstance(inp.clearance_basis, str) or inp.clearance_basis not in VALID_CLEARANCE_BASES:
        raise ValueError(f"clearance_basis must be one of {VALID_CLEARANCE_BASES}; got {inp.clearance_basis!r}.")

    t = require_finite_number(inp.sheet_thickness_mm, "sheet_thickness_mm", min_value=0.2, max_value=12.0)
    require_finite_number(inp.cut_perimeter_mm, "cut_perimeter_mm", min_value=0.0, min_inclusive=False)
    uts = require_finite_number(inp.ultimate_tensile_mpa, "ultimate_tensile_mpa", min_value=100.0, max_value=2200.0)
    c_in = require_finite_number(inp.clearance_value_mm, "clearance_value_mm", min_value=0.0, min_inclusive=False)
    require_finite_number(inp.measured_burr_height_mm, "measured_burr_height_mm", min_value=0.0)
    require_finite_number(inp.blank_camber_mm, "blank_camber_mm", min_value=0.0)
    require_finite_number(inp.camber_span_mm, "camber_span_mm", min_value=0.0, min_inclusive=False)
    p_nom = require_finite_number(inp.nominal_feed_pitch_mm, "nominal_feed_pitch_mm", min_value=0.0, min_inclusive=False)
    require_finite_number(inp.actual_feed_pitch_mm, "actual_feed_pitch_mm", min_value=0.0, min_inclusive=False)
    w_coil = require_finite_number(inp.coil_width_mm, "coil_width_mm", min_value=0.0, min_inclusive=False)
    a_blank = require_finite_number(inp.blank_area_mm2, "blank_area_mm2", min_value=0.0, min_inclusive=False)
    n_blanks = require_positive_int(inp.blanks_per_pitch, "blanks_per_pitch", min_value=1)
    require_bool(inp.coil_edge_damage_detected, "coil_edge_damage_detected")
    require_finite_number(inp.stripping_factor, "stripping_factor", min_value=0.05, max_value=0.25)
    require_finite_number(inp.safety_factor, "safety_factor", min_value=1.0, max_value=2.0)

    if inp.press_rated_capacity_kn is not None:
        require_finite_number(inp.press_rated_capacity_kn, "press_rated_capacity_kn", min_value=0.0, min_inclusive=False)

    # Normalize clearance and enforce physical upper bound c_side < t
    c_side = c_in if inp.clearance_basis == "per_side" else (c_in / 2.0)
    if c_side >= t:
        raise ValueError(
            f"Normalized per-side clearance ({c_side:.4f} mm from {inp.clearance_basis}={c_in}) must be < sheet_thickness_mm ({t} mm)."
        )

    # Physical nesting bound: total blank area per pitch cannot exceed strip area per pitch
    strip_area = w_coil * p_nom
    if (n_blanks * a_blank) > strip_area:
        raise ValueError(
            f"Total blank area per pitch ({n_blanks} * {a_blank} = {n_blanks * a_blank} mm^2) exceeds strip area ({strip_area} mm^2)."
        )

    # Optional shear strength / shear ratio validation
    if inp.shear_ratio_k is not None:
        k_tau = require_finite_number(inp.shear_ratio_k, "shear_ratio_k", min_value=0.50, min_inclusive=False, max_value=0.95)
    else:
        k_tau = profile.default_shear_ratios_k[inp.material_family]

    if inp.shear_strength_mpa is not None:
        tau_u = require_finite_number(inp.shear_strength_mpa, "shear_strength_mpa", min_value=0.0, min_inclusive=False)
        tau_source = "measured"
    else:
        tau_u = k_tau * uts
        tau_source = "estimated_from_uts"

    return c_side, tau_u, k_tau, tau_source


def evaluate_blanking(
    inp: BlankingInput,
    profile: Optional[BlankingThresholdProfile] = None,
) -> BlankingResult:
    """Evaluates cold blanking mechanics, edge quality, feed accuracy, and nesting utilization."""
    active_profile = profile or default_blanking_profile()
    c_side, tau_u, k_tau, tau_source = _validate_inputs(inp, active_profile)

    t = float(inp.sheet_thickness_mm)
    L = float(inp.cut_perimeter_mm)
    ks = float(inp.stripping_factor)
    sf = float(inp.safety_factor)
    p_nom = float(inp.nominal_feed_pitch_mm)
    p_act = float(inp.actual_feed_pitch_mm)
    w_coil = float(inp.coil_width_mm)
    a_blank = float(inp.blank_area_mm2)
    n_blanks = inp.blanks_per_pitch

    # 1. Clearance normalization
    c_total = 2.0 * c_side
    c_pct_side = (c_side / t) * 100.0
    c_pct_total = (c_total / t) * 100.0

    # 2-5. Estimated static forces & unit conversions
    f_cut_n = L * t * tau_u
    f_cut_kn = f_cut_n / N_PER_KN
    f_cut_tf = f_cut_n / N_PER_METRIC_TF
    f_cut_stf = f_cut_n / N_PER_US_SHORT_TONF

    f_strip_kn = ks * f_cut_kn
    f_strip_tf = ks * f_cut_tf
    f_strip_stf = ks * f_cut_stf

    f_req_kn = (f_cut_kn + f_strip_kn) * sf
    f_req_tf = (f_cut_tf + f_strip_tf) * sf
    f_req_stf = (f_cut_stf + f_strip_stf) * sf

    press_util_pct: Optional[float] = None
    if inp.press_rated_capacity_kn is not None:
        press_util_pct = (f_req_kn / float(inp.press_rated_capacity_kn)) * 100.0

    # 6-9. Burr, camber, feed pitch error, material utilization
    burr_pct = (float(inp.measured_burr_height_mm) / t) * 100.0
    camber_rate = (float(inp.blank_camber_mm) / float(inp.camber_span_mm)) * 1000.0
    dp_abs = abs(p_act - p_nom)
    dp_rel_pct = (dp_abs / p_nom) * 100.0
    strip_area = w_coil * p_nom
    mat_util_pct = ((n_blanks * a_blank) / strip_area) * 100.0
    scrap_pct = 100.0 - mat_util_pct

    findings: List[EngineeringFinding] = []

    # Check clearance window (inclusive pass)
    clr_spec = active_profile.clearance_windows_per_side_pct[inp.material_family]
    if clr_spec.min_value is not None and c_pct_side < clr_spec.min_value:
        findings.append(
            EngineeringFinding(
                code="blanking_under_clearance",
                severity="FAIL",
                metric="clearance_per_side_pct",
                observed_value=round(c_pct_side, 3),
                limit_reference=f"[{clr_spec.min_value}, {clr_spec.max_value}]% ({clr_spec.validation_status})",
                message=f"Per-side clearance {c_pct_side:.2f}% < {clr_spec.min_value:.1f}% minimum; risk of secondary shear and accelerated punch/die wear.",
            )
        )
    elif clr_spec.max_value is not None and c_pct_side > clr_spec.max_value:
        findings.append(
            EngineeringFinding(
                code="blanking_over_clearance",
                severity="FAIL",
                metric="clearance_per_side_pct",
                observed_value=round(c_pct_side, 3),
                limit_reference=f"[{clr_spec.min_value}, {clr_spec.max_value}]% ({clr_spec.validation_status})",
                message=f"Per-side clearance {c_pct_side:.2f}% > {clr_spec.max_value:.1f}% maximum; risk of excessive burr and edge rollover.",
            )
        )

    # Check burr height ratio (inclusive pass)
    burr_spec = active_profile.burr_max_pct
    if burr_spec.max_value is not None and burr_pct > burr_spec.max_value:
        findings.append(
            EngineeringFinding(
                code="blanking_excessive_burr",
                severity="FAIL",
                metric="burr_pct_of_thickness",
                observed_value=round(burr_pct, 3),
                limit_reference=f"<= {burr_spec.max_value}% ({burr_spec.validation_status})",
                message=f"Burr height {burr_pct:.2f}% of thickness exceeds {burr_spec.max_value:.1f}% limit; inspect blade sharpness and clearance.",
            )
        )

    # Check camber rate (inclusive pass)
    camber_spec = active_profile.camber_max_mm_per_m
    if camber_spec.max_value is not None and camber_rate > camber_spec.max_value:
        findings.append(
            EngineeringFinding(
                code="blanking_excessive_camber",
                severity="FAIL",
                metric="camber_mm_per_m",
                observed_value=round(camber_rate, 3),
                limit_reference=f"<= {camber_spec.max_value} mm/m ({camber_spec.validation_status})",
                message=f"Blank camber {camber_rate:.3f} mm/m exceeds {camber_spec.max_value:.2f} mm/m limit; inspect leveler roll setup and coil slit edge.",
            )
        )

    # Check feed pitch error (both absolute and relative, inclusive pass)
    abs_spec = active_profile.feed_pitch_max_abs_mm
    rel_spec = active_profile.feed_pitch_max_rel_pct
    if (abs_spec.max_value is not None and dp_abs > abs_spec.max_value) or (
        rel_spec.max_value is not None and dp_rel_pct > rel_spec.max_value
    ):
        findings.append(
            EngineeringFinding(
                code="blanking_feed_pitch_error",
                severity="FAIL",
                metric="feed_pitch_error",
                observed_value={"abs_mm": round(dp_abs, 4), "rel_pct": round(dp_rel_pct, 4)},
                limit_reference=f"<= {abs_spec.max_value} mm and <= {rel_spec.max_value}% ({abs_spec.validation_status})",
                message=f"Servo feed pitch error {dp_abs:.3f} mm ({dp_rel_pct:.4f}%) exceeds configured tolerance; check roll slip and encoder calibration.",
            )
        )

    # Check coil-edge damage flag
    if inp.coil_edge_damage_detected:
        findings.append(
            EngineeringFinding(
                code="blanking_coil_edge_damage",
                severity="FAIL",
                metric="coil_edge_damage_detected",
                observed_value=True,
                limit_reference="False",
                message="Coil-edge damage detected; quarantine coil, inspect grabber pads/uncoiler guides, and check for blank camber or edge cracks.",
            )
        )

    # Check static press capacity utilization (inclusive pass)
    press_spec = active_profile.press_utilization_max_pct
    if press_util_pct is not None and press_spec.max_value is not None and press_util_pct > press_spec.max_value:
        findings.append(
            EngineeringFinding(
                code="blanking_static_press_utilization_exceeded",
                severity="FAIL",
                metric="estimated_static_press_utilization_pct",
                observed_value=round(press_util_pct, 2),
                limit_reference=f"<= {press_spec.max_value}% ({press_spec.validation_status})",
                message=f"Estimated static press utilization {press_util_pct:.2f}% exceeds {press_spec.max_value:.1f}% advisory limit; verify press force-stroke curve and die shear angle.",
            )
        )

    # Economic advisory: material utilization (strict < warn_below)
    util_spec = active_profile.material_utilization_warn_below_pct
    if util_spec.warn_below is not None and mat_util_pct < util_spec.warn_below:
        findings.append(
            EngineeringFinding(
                code="blanking_low_material_utilization",
                severity="WARN",
                metric="material_utilization_pct",
                observed_value=round(mat_util_pct, 2),
                limit_reference=f">= {util_spec.warn_below}% ({util_spec.validation_status})",
                message=f"Material utilization {mat_util_pct:.2f}% (scrap {scrap_pct:.2f}%) is below {util_spec.warn_below:.1f}% economic advisory target.",
            )
        )

    # Informational advisory: high-strength material review (NOT a definitive snap-through diagnosis)
    if float(inp.ultimate_tensile_mpa) >= active_profile.high_strength_review_uts_mpa:
        findings.append(
            EngineeringFinding(
                code="high_strength_material_review",
                severity="INFO",
                metric="ultimate_tensile_mpa",
                observed_value=float(inp.ultimate_tensile_mpa),
                limit_reference=f">= {active_profile.high_strength_review_uts_mpa} MPa (advisory review)",
                message="High-strength sheet (>= 780 MPa UTS): advisory engineering review recommended for breakthrough/snap-through shock, press frame damping, and die-steel grade.",
            )
        )

    # Overall status (INFO advisories do not downgrade PASS)
    severities = {f.severity for f in findings}
    if "FAIL" in severities:
        status = "FAIL"
    elif "WARN" in severities:
        status = "WARN"
    else:
        status = "PASS"

    metrics: Dict[str, Any] = {
        "clearance_per_side_mm": round(c_side, 4),
        "clearance_total_diametral_mm": round(c_total, 4),
        "clearance_per_side_pct": round(c_pct_side, 2),
        "clearance_total_diametral_pct": round(c_pct_total, 2),
        "effective_shear_strength_mpa": round(tau_u, 2),
        "estimated_static_cutting_force_n": round(f_cut_n, 2),
        "estimated_static_cutting_force_kn": round(f_cut_kn, 3),
        "estimated_static_cutting_force_metric_tf": round(f_cut_tf, 3),
        "estimated_static_cutting_force_us_stf": round(f_cut_stf, 3),
        "estimated_static_stripping_force_kn": round(f_strip_kn, 3),
        "estimated_static_stripping_force_metric_tf": round(f_strip_tf, 3),
        "estimated_static_stripping_force_us_stf": round(f_strip_stf, 3),
        "estimated_static_required_force_kn": round(f_req_kn, 3),
        "estimated_static_required_force_metric_tf": round(f_req_tf, 3),
        "estimated_static_required_force_us_stf": round(f_req_stf, 3),
        "estimated_static_press_utilization_pct": round(press_util_pct, 2) if press_util_pct is not None else None,
        "burr_pct_of_thickness": round(burr_pct, 2),
        "camber_mm_per_m": round(camber_rate, 3),
        "feed_pitch_error_abs_mm": round(dp_abs, 4),
        "feed_pitch_error_rel_pct": round(dp_rel_pct, 4),
        "material_utilization_pct": round(mat_util_pct, 2),
        "engineered_scrap_pct": round(scrap_pct, 2),
        "blanks_per_pitch": n_blanks,
    }

    provenance = CalculationProvenance(
        module_version=BLANKING_MODULE_VERSION,
        threshold_profile_version=active_profile.profile_version,
        boundary_convention="inclusive_pass_on_limits_strict_warn_below_utilization",
        advisory_only=True,
        details={
            "material_family": inp.material_family,
            "clearance_basis_input": inp.clearance_basis,
            "shear_strength_source": tau_source,
            "shear_ratio_k_used": k_tau if tau_source == "estimated_from_uts" else None,
            "blanks_per_pitch_used": n_blanks,
            "force_basis": "estimated_static_flat_punch_not_verified_dynamic_peak",
            "nesting_assumption": "rectangular_strip_width_x_pitch_excluding_coil_end_crops",
        },
    )

    return BlankingResult(status=status, metrics=metrics, findings=findings, provenance=provenance)
