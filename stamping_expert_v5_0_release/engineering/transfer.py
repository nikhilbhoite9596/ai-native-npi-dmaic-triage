"""Standalone Transfer Die Stamping Engineering Module (Stage 3C — Stamping Expert v5.0).

Process classification:
  - Transfer die stamping: single multi-station press with synchronized 2D/3D transfer bars
    moving individual blanks/parts sequentially through N >= 2 die stations.
  - Station count and operation sequence are input configuration, not module identity.
  - Strictly advisory-only (`advisory_only=True`): never issues PLC, press, or servo-transfer
    control commands and never claims IEC 61508 / ISO 13849 / ISO 10218 safety certification.

Governing Equations & Canonical Units (kN, mm, deg, s, kN*m, MPa, kJ):
  1. Total press load:
       F_total = sum(F_i) [kN]
       U_press = (F_total / R_press) * 100 [%]
       U_i     = (F_i / R_i) * 100 [%] (when per-station die rating R_i is provided)
       Conversions: 1 metric tf = 9.80665 kN; 1 US stf = 8.896443230521 kN.
  2. Bed eccentricity & overturning moment (X transfer axis relative to press centerline x=0):
       x_cop   = sum(F_i * x_i) / F_total [mm]  (defined when F_total > 0; None when F_total == 0)
       M_x     = (|x_cop| * F_total) / 1000.0 [kN*m]  (0.0 when F_total == 0)
       U_Mx    = (M_x / M_rated) * 100 [%]  (when M_rated is provided)
  3. Press work energy (optional pair):
       U_E     = (E_meas / E_rated) * 100 [%]
  4. 3D transfer-bar crank-angle synchronization & pitch accuracy:
       T_cycle = 60.0 / SPM_ideal [s]
       dTheta  = theta_avail - theta_req [deg]   (< 0 deg -> CRITICAL_BLOCK collision risk)
       dt_marg = (dTheta / 360.0) * T_cycle [s]
       e_abs   = |P_act - P_nom| [mm],  e_rel = (e_abs / P_nom) * 100 [%]
  5. Production analytics & OEE (consistent with audited Stage 3B measurement basis):
       JPH_ideal = SPM_ideal * 60.0
       JPH_good_ideal = JPH_ideal * A * Q
       When actual_gross_jph_running is provided (measured gross parts per actual running hour):
         P = min(1.0, actual_gross_jph_running / JPH_ideal)  (WARN if actual > ideal)
         actual_gross_jph_planned = actual_gross_jph_running * A
         actual_good_jph_planned  = actual_gross_jph_running * A * Q
         OEE = A * P * Q * 100 [%]
       When actual_gross_jph_running is None:
         P, OEE, actual_gross_jph_planned, actual_good_jph_planned = None (not_assessed).

Documented Calculation Boundaries:
  1. Quasi-static station load superposition is used rather than transient crank-angle force curves.
  2. Eccentricity evaluates 1D X-axis (left-right) overturning moment rather than full 2D gib-contact FEA.
  3. Crank-angle synchronization uses angular window margin rather than 3D CAD finger-sweep collision modeling.
  4. Transfer pitch accuracy evaluates scalar nominal vs. measured pitch without dynamic bar vibration analysis.
  5. Forming, thinning, FLD, springback, and Cpk thresholds are configurable illustrative defaults requiring
     plant die-card and press-chart validation.
  6. Production OEE requires measured `actual_gross_jph_running`; missing measurements are never assumed to be 100%.
  7. High-strength sheet (>= 780 MPa UTS) triggers an informational advisory review, never a definitive failure.
  8. Outputs are strictly advisory decision support and never authorize automated press or transfer execution.
"""

from dataclasses import asdict, dataclass
import math
from typing import Any, Dict, List, Optional, Tuple

from core.schemas import (
    CalculationProvenance,
    EngineeringFinding,
    ThresholdSpec,
    require_bool,
    require_finite_number,
)

TRANSFER_MODULE_VERSION = "engineering.transfer@5.0.0"
TRANSFER_PROFILE_VERSION = "transfer-v5.0-illustrative"

KN_PER_METRIC_TF = 9.80665
KN_PER_US_STF = 8.896443230521

VALID_MATERIAL_FAMILIES: Tuple[str, ...] = (
    "mild_steel",
    "hsla",
    "ahss_dp_cp",
    "aluminum_5xxx_6xxx",
)

VALID_OPERATION_TYPES: Tuple[str, ...] = (
    "blank_cutoff",
    "draw",
    "redraw",
    "restrike",
    "form",
    "trim",
    "pierce",
    "trim_pierce",
    "flange",
    "cam_pierce",
    "cam_flange",
    "idle",
)

_STATUS_SEVERITY: Dict[str, int] = {
    "PASS": 0,
    "WARN": 1,
    "FAIL": 2,
    "CRITICAL_BLOCK": 3,
}

CANONICAL_INPUT_UNITS: Dict[str, str] = {
    "sheet_thickness_mm": "mm",
    "ultimate_tensile_mpa": "MPa",
    "press_rated_capacity_kn": "kN",
    "rated_eccentric_moment_knm": "kN*m",
    "rated_press_energy_kj": "kJ",
    "measured_press_energy_kj": "kJ",
    "ideal_spm": "strokes/min",
    "available_crank_window_deg": "deg",
    "required_transfer_angle_deg": "deg",
    "nominal_transfer_pitch_mm": "mm",
    "measured_transfer_pitch_mm": "mm",
    "measured_thinning_pct": "%",
    "fld_safety_margin_pct": "%",
    "measured_springback_deg": "deg",
    "flange_deviation_mm": "mm",
    "dimensional_cpk": "dimensionless",
    "availability_ratio": "0..1",
    "quality_ratio": "0..1",
    "actual_gross_jph_running": "parts/running_hour",
    "station.measured_load_kn": "kN",
    "station.x_position_mm": "mm",
    "station.station_rated_capacity_kn": "kN",
}

CALCULATION_BOUNDARIES: List[str] = [
    "Quasi-static superposition of station peak loads; does not model transient crank-angle force curves.",
    "1D X-axis (left-right) bed center-of-pressure and overturning moment; does not perform 2D gib-contact FEA.",
    "Crank-angle window clearance margin only; does not replace 3D CAD transfer-finger sweep collision simulation.",
    "Scalar transfer pitch error; does not model servo-bar inertia, vibration, or suction-cup slip dynamics.",
    "All default limits are configurable illustrative defaults requiring validation against plant die/press charts.",
    "OEE and performance ratio require measured actual_gross_jph_running; missing data is marked not_assessed.",
    "High-strength sheet (>= 780 MPa UTS) emits an INFO advisory review only; never a standalone safety block.",
    "Advisory-only decision support; no PLC, press, or transfer-bar control authority or safety certification.",
]


def _merge_status(current: str, incoming: str) -> str:
    return incoming if _STATUS_SEVERITY.get(incoming, 0) > _STATUS_SEVERITY.get(current, 0) else current


@dataclass(frozen=True)
class TransferThresholdProfile:
    """Configurable illustrative threshold profile for transfer die stamping."""

    profile_version: str
    press_load_max_pct: ThresholdSpec
    press_overload_critical_pct: float
    station_load_max_pct: ThresholdSpec
    station_overload_critical_pct: float
    eccentric_moment_max_pct: ThresholdSpec
    eccentric_moment_critical_pct: float
    press_energy_max_pct: ThresholdSpec
    crank_angle_margin_min_deg: ThresholdSpec
    transfer_pitch_error_max_mm: ThresholdSpec
    thinning_max_pct_by_material: Dict[str, ThresholdSpec]
    fld_margin_min_pct: ThresholdSpec
    springback_max_deg: ThresholdSpec
    flange_deviation_max_mm: ThresholdSpec
    cpk_pass_min: float
    cpk_warn_min: float
    cpk_spec: ThresholdSpec
    oee_warn_below_pct: ThresholdSpec
    high_strength_review_uts_mpa: float


def default_transfer_profile() -> TransferThresholdProfile:
    """Returns the default illustrative transfer stamping threshold profile."""
    return TransferThresholdProfile(
        profile_version=TRANSFER_PROFILE_VERSION,
        press_load_max_pct=ThresholdSpec(
            name="press_load_utilization_max_pct",
            unit="%",
            max_value=85.0,
            boundary_rule="inclusive_pass_critical_above_100",
            validation_status="illustrative_default",
            source="Illustrative continuous press-tonnage limit; validate against press tonnage chart.",
        ),
        press_overload_critical_pct=100.0,
        station_load_max_pct=ThresholdSpec(
            name="station_load_utilization_max_pct",
            unit="%",
            max_value=85.0,
            boundary_rule="inclusive_pass_critical_above_100",
            validation_status="illustrative_default",
            source="Illustrative per-station die-load limit; validate against die structural rating.",
        ),
        station_overload_critical_pct=100.0,
        eccentric_moment_max_pct=ThresholdSpec(
            name="eccentric_moment_utilization_max_pct",
            unit="%",
            max_value=85.0,
            boundary_rule="inclusive_pass_critical_above_100",
            validation_status="illustrative_default",
            source="Illustrative off-center overturning moment limit; validate against press gib rating.",
        ),
        eccentric_moment_critical_pct=100.0,
        press_energy_max_pct=ThresholdSpec(
            name="press_energy_utilization_max_pct",
            unit="%",
            max_value=80.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative flywheel/servo work-energy limit; validate against press energy curve.",
        ),
        crank_angle_margin_min_deg=ThresholdSpec(
            name="crank_angle_margin_min_deg",
            unit="deg",
            min_value=15.0,
            boundary_rule="inclusive_pass_critical_below_0",
            validation_status="illustrative_default",
            source="Illustrative 3D transfer-bar crank-angle clearance margin; < 0 deg is a collision block.",
        ),
        transfer_pitch_error_max_mm=ThresholdSpec(
            name="transfer_pitch_error_max_mm",
            unit="mm",
            max_value=0.30,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative servo transfer-bar pitch repeatability tolerance; validate against die pilot lead-in.",
        ),
        thinning_max_pct_by_material={
            "mild_steel": ThresholdSpec(
                name="thinning_max_pct_mild_steel",
                unit="%",
                max_value=22.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative mild-steel thinning ceiling; validate against part FLD/AutoForm buyoff.",
            ),
            "hsla": ThresholdSpec(
                name="thinning_max_pct_hsla",
                unit="%",
                max_value=18.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative HSLA thinning ceiling; validate per grade.",
            ),
            "ahss_dp_cp": ThresholdSpec(
                name="thinning_max_pct_ahss_dp_cp",
                unit="%",
                max_value=15.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative AHSS thinning ceiling; validate per grade and radius.",
            ),
            "aluminum_5xxx_6xxx": ThresholdSpec(
                name="thinning_max_pct_aluminum_5xxx_6xxx",
                unit="%",
                max_value=20.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative aluminum thinning ceiling; validate per alloy temper.",
            ),
        },
        fld_margin_min_pct=ThresholdSpec(
            name="fld_safety_margin_min_pct",
            unit="%",
            min_value=15.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative FLD safety margin; validate against strain-grid/CAE buyoff.",
        ),
        springback_max_deg=ThresholdSpec(
            name="measured_springback_max_deg",
            unit="deg",
            max_value=2.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative springback tolerance; validate against GD&T callout.",
        ),
        flange_deviation_max_mm=ThresholdSpec(
            name="flange_deviation_max_mm",
            unit="mm",
            max_value=0.50,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative BIW flange tolerance; validate against CMM/VSE buyoff.",
        ),
        cpk_pass_min=1.33,
        cpk_warn_min=1.00,
        cpk_spec=ThresholdSpec(
            name="dimensional_cpk",
            unit="dimensionless",
            min_value=1.00,
            warn_below=1.33,
            boundary_rule="inclusive_pass_warn_between_min_value_and_warn_below",
            validation_status="illustrative_default",
            source="Illustrative automotive PPAP capability tiers (>= 1.33 PASS, [1.00, 1.33) WARN, < 1.00 FAIL).",
        ),
        oee_warn_below_pct=ThresholdSpec(
            name="oee_warn_below_pct",
            unit="%",
            warn_below=80.0,
            boundary_rule="strict_warn_below",
            validation_status="illustrative_default",
            source="Illustrative production OEE advisory; never triggers a safety block.",
        ),
        high_strength_review_uts_mpa=780.0,
    )


def _require_threshold_spec(spec: Any, name: str) -> ThresholdSpec:
    if not isinstance(spec, ThresholdSpec):
        raise TypeError(f"profile.{name} must be a ThresholdSpec; got {type(spec).__name__}.")
    return spec


def _validate_transfer_profile(profile: TransferThresholdProfile) -> None:
    """Strictly validates a TransferThresholdProfile before calculations run."""
    if not isinstance(profile, TransferThresholdProfile):
        raise TypeError(f"profile must be a TransferThresholdProfile; got {type(profile).__name__}.")
    if not isinstance(profile.profile_version, str) or not profile.profile_version.strip():
        raise ValueError("profile.profile_version must be a non-empty string.")

    # Non-weakening critical limits (<= 100.0% rated capacity / moment)
    p_crit = require_finite_number(
        profile.press_overload_critical_pct,
        "profile.press_overload_critical_pct",
        min_value=0.0,
        min_inclusive=False,
        max_value=100.0,
    )
    p_load = _require_threshold_spec(profile.press_load_max_pct, "press_load_max_pct")
    require_finite_number(
        p_load.max_value,
        "profile.press_load_max_pct.max_value",
        min_value=0.0,
        min_inclusive=False,
        max_value=p_crit,
    )

    s_crit = require_finite_number(
        profile.station_overload_critical_pct,
        "profile.station_overload_critical_pct",
        min_value=0.0,
        min_inclusive=False,
        max_value=100.0,
    )
    s_load = _require_threshold_spec(profile.station_load_max_pct, "station_load_max_pct")
    require_finite_number(
        s_load.max_value,
        "profile.station_load_max_pct.max_value",
        min_value=0.0,
        min_inclusive=False,
        max_value=s_crit,
    )

    m_crit = require_finite_number(
        profile.eccentric_moment_critical_pct,
        "profile.eccentric_moment_critical_pct",
        min_value=0.0,
        min_inclusive=False,
        max_value=100.0,
    )
    m_spec = _require_threshold_spec(profile.eccentric_moment_max_pct, "eccentric_moment_max_pct")
    require_finite_number(
        m_spec.max_value,
        "profile.eccentric_moment_max_pct.max_value",
        min_value=0.0,
        min_inclusive=False,
        max_value=m_crit,
    )

    e_spec = _require_threshold_spec(profile.press_energy_max_pct, "press_energy_max_pct")
    require_finite_number(
        e_spec.max_value,
        "profile.press_energy_max_pct.max_value",
        min_value=0.0,
        min_inclusive=False,
        max_value=100.0,
    )

    # Crank-angle minimum margin cannot weaken below 0.0 deg collision boundary
    ca_spec = _require_threshold_spec(profile.crank_angle_margin_min_deg, "crank_angle_margin_min_deg")
    require_finite_number(
        ca_spec.min_value,
        "profile.crank_angle_margin_min_deg.min_value",
        min_value=0.0,
        max_value=180.0,
    )

    pitch_spec = _require_threshold_spec(profile.transfer_pitch_error_max_mm, "transfer_pitch_error_max_mm")
    require_finite_number(
        pitch_spec.max_value,
        "profile.transfer_pitch_error_max_mm.max_value",
        min_value=0.0,
        min_inclusive=False,
    )

    if not isinstance(profile.thinning_max_pct_by_material, dict):
        raise TypeError("profile.thinning_max_pct_by_material must be a dict mapping material families to ThresholdSpec.")
    for fam in VALID_MATERIAL_FAMILIES:
        if fam not in profile.thinning_max_pct_by_material:
            raise ValueError(f"profile.thinning_max_pct_by_material is missing required material family {fam!r}.")
        tspec = _require_threshold_spec(profile.thinning_max_pct_by_material[fam], f"thinning_max_pct_by_material[{fam!r}]")
        require_finite_number(
            tspec.max_value,
            f"profile.thinning_max_pct_by_material[{fam!r}].max_value",
            min_value=0.0,
            min_inclusive=False,
            max_value=100.0,
            max_inclusive=False,
        )

    fld = _require_threshold_spec(profile.fld_margin_min_pct, "fld_margin_min_pct")
    require_finite_number(fld.min_value, "profile.fld_margin_min_pct.min_value", min_value=0.0, max_value=100.0)

    sb = _require_threshold_spec(profile.springback_max_deg, "springback_max_deg")
    require_finite_number(sb.max_value, "profile.springback_max_deg.max_value", min_value=0.0, min_inclusive=False)

    flange = _require_threshold_spec(profile.flange_deviation_max_mm, "flange_deviation_max_mm")
    require_finite_number(flange.max_value, "profile.flange_deviation_max_mm.max_value", min_value=0.0, min_inclusive=False)

    # Strict Cpk profile consistency (matches audited Stage 3B R2 rules)
    cpk_warn = require_finite_number(profile.cpk_warn_min, "profile.cpk_warn_min", min_value=0.0, min_inclusive=False)
    cpk_pass = require_finite_number(profile.cpk_pass_min, "profile.cpk_pass_min", min_value=cpk_warn)
    cpk_spec = _require_threshold_spec(profile.cpk_spec, "cpk_spec")
    cpk_spec_min = require_finite_number(cpk_spec.min_value, "profile.cpk_spec.min_value", min_value=0.0, min_inclusive=False)
    cpk_spec_warn = require_finite_number(cpk_spec.warn_below, "profile.cpk_spec.warn_below", min_value=0.0, min_inclusive=False)
    if cpk_spec.max_value is not None:
        require_finite_number(cpk_spec.max_value, "profile.cpk_spec.max_value", min_value=cpk_pass)
    if not math.isclose(cpk_spec_min, cpk_warn, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError(
            f"profile.cpk_spec.min_value ({cpk_spec_min}) must match profile.cpk_warn_min ({cpk_warn})."
        )
    if not math.isclose(cpk_spec_warn, cpk_pass, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError(
            f"profile.cpk_spec.warn_below ({cpk_spec_warn}) must match profile.cpk_pass_min ({cpk_pass})."
        )

    oee = _require_threshold_spec(profile.oee_warn_below_pct, "oee_warn_below_pct")
    require_finite_number(oee.warn_below, "profile.oee_warn_below_pct.warn_below", min_value=0.0, max_value=100.0)

    require_finite_number(
        profile.high_strength_review_uts_mpa,
        "profile.high_strength_review_uts_mpa",
        min_value=0.0,
        min_inclusive=False,
    )


@dataclass(frozen=True)
class TransferStationInput:
    """Validated per-station input inside a multi-station transfer press."""

    station_id: str
    operation_type: str
    measured_load_kn: float
    x_position_mm: float
    station_rated_capacity_kn: Optional[float] = None


@dataclass(frozen=True)
class TransferInput:
    """Validated process-level input contract for transfer die stamping evaluation."""

    material_family: str
    sheet_thickness_mm: float
    ultimate_tensile_mpa: float
    press_rated_capacity_kn: float
    stations: Tuple[TransferStationInput, ...]
    ideal_spm: float
    available_crank_window_deg: float
    required_transfer_angle_deg: float
    crank_angle_interlock_verified: bool
    measured_thinning_pct: float
    fld_safety_margin_pct: float
    availability_ratio: float
    quality_ratio: float
    part_in_station_sensor_fault: bool = False
    finger_clamp_fault: bool = False
    double_blank_detected: bool = False
    rated_eccentric_moment_knm: Optional[float] = None
    rated_press_energy_kj: Optional[float] = None
    measured_press_energy_kj: Optional[float] = None
    nominal_transfer_pitch_mm: Optional[float] = None
    measured_transfer_pitch_mm: Optional[float] = None
    measured_springback_deg: Optional[float] = None
    flange_deviation_mm: Optional[float] = None
    dimensional_cpk: Optional[float] = None
    actual_gross_jph_running: Optional[float] = None


@dataclass(frozen=True)
class TransferResult:
    """Structured advisory output with station diagnostics, coverage, findings, and provenance."""

    status: str  # "PASS", "WARN", "FAIL", "CRITICAL_BLOCK"
    metrics: Dict[str, Any]
    findings: List[EngineeringFinding]
    provenance: CalculationProvenance


def _validate_inputs(inp: TransferInput) -> None:
    if not isinstance(inp, TransferInput):
        raise TypeError(f"inp must be a TransferInput; got {type(inp).__name__}.")

    if not isinstance(inp.material_family, str) or inp.material_family not in VALID_MATERIAL_FAMILIES:
        raise ValueError(f"material_family must be one of {VALID_MATERIAL_FAMILIES}; got {inp.material_family!r}.")

    require_finite_number(inp.sheet_thickness_mm, "sheet_thickness_mm", min_value=0.2, max_value=12.0)
    require_finite_number(inp.ultimate_tensile_mpa, "ultimate_tensile_mpa", min_value=100.0, max_value=2200.0)
    require_finite_number(inp.press_rated_capacity_kn, "press_rated_capacity_kn", min_value=0.0, min_inclusive=False)
    require_finite_number(inp.ideal_spm, "ideal_spm", min_value=0.0, min_inclusive=False)
    require_finite_number(
        inp.available_crank_window_deg,
        "available_crank_window_deg",
        min_value=0.0,
        min_inclusive=False,
        max_value=360.0,
    )
    require_finite_number(
        inp.required_transfer_angle_deg,
        "required_transfer_angle_deg",
        min_value=0.0,
        min_inclusive=False,
        max_value=360.0,
    )
    require_finite_number(inp.measured_thinning_pct, "measured_thinning_pct", min_value=0.0, max_value=100.0, max_inclusive=False)
    require_finite_number(inp.fld_safety_margin_pct, "fld_safety_margin_pct")
    require_finite_number(inp.availability_ratio, "availability_ratio", min_value=0.0, max_value=1.0)
    require_finite_number(inp.quality_ratio, "quality_ratio", min_value=0.0, max_value=1.0)

    require_bool(inp.crank_angle_interlock_verified, "crank_angle_interlock_verified")
    require_bool(inp.part_in_station_sensor_fault, "part_in_station_sensor_fault")
    require_bool(inp.finger_clamp_fault, "finger_clamp_fault")
    require_bool(inp.double_blank_detected, "double_blank_detected")

    if inp.rated_eccentric_moment_knm is not None:
        require_finite_number(inp.rated_eccentric_moment_knm, "rated_eccentric_moment_knm", min_value=0.0, min_inclusive=False)

    if (inp.rated_press_energy_kj is None) != (inp.measured_press_energy_kj is None):
        raise ValueError("rated_press_energy_kj and measured_press_energy_kj must both be provided or both be None.")
    if inp.rated_press_energy_kj is not None:
        require_finite_number(inp.rated_press_energy_kj, "rated_press_energy_kj", min_value=0.0, min_inclusive=False)
        require_finite_number(inp.measured_press_energy_kj, "measured_press_energy_kj", min_value=0.0)

    if (inp.nominal_transfer_pitch_mm is None) != (inp.measured_transfer_pitch_mm is None):
        raise ValueError("nominal_transfer_pitch_mm and measured_transfer_pitch_mm must both be provided or both be None.")
    if inp.nominal_transfer_pitch_mm is not None:
        require_finite_number(inp.nominal_transfer_pitch_mm, "nominal_transfer_pitch_mm", min_value=0.0, min_inclusive=False)
        require_finite_number(inp.measured_transfer_pitch_mm, "measured_transfer_pitch_mm", min_value=0.0, min_inclusive=False)

    if inp.measured_springback_deg is not None:
        require_finite_number(inp.measured_springback_deg, "measured_springback_deg", min_value=0.0)
    if inp.flange_deviation_mm is not None:
        require_finite_number(inp.flange_deviation_mm, "flange_deviation_mm", min_value=0.0)
    if inp.dimensional_cpk is not None:
        require_finite_number(inp.dimensional_cpk, "dimensional_cpk", min_value=0.0)
    if inp.actual_gross_jph_running is not None:
        require_finite_number(inp.actual_gross_jph_running, "actual_gross_jph_running", min_value=0.0)

    if not isinstance(inp.stations, tuple):
        raise TypeError(f"stations must be a tuple of TransferStationInput; got {type(inp.stations).__name__}.")
    if len(inp.stations) < 2:
        raise ValueError(f"stations must contain at least 2 stations for transfer stamping; got {len(inp.stations)}.")

    seen_ids = set()
    for idx, st in enumerate(inp.stations):
        if not isinstance(st, TransferStationInput):
            raise TypeError(f"stations[{idx}] must be a TransferStationInput; got {type(st).__name__}.")
        if not isinstance(st.station_id, str) or not st.station_id.strip():
            raise ValueError(f"stations[{idx}].station_id must be a non-empty string.")
        if st.station_id in seen_ids:
            raise ValueError(f"Duplicate station_id detected: {st.station_id!r}.")
        seen_ids.add(st.station_id)
        if not isinstance(st.operation_type, str) or st.operation_type not in VALID_OPERATION_TYPES:
            raise ValueError(f"stations[{idx}].operation_type must be one of {VALID_OPERATION_TYPES}; got {st.operation_type!r}.")
        require_finite_number(st.measured_load_kn, f"stations[{idx}].measured_load_kn", min_value=0.0)
        require_finite_number(st.x_position_mm, f"stations[{idx}].x_position_mm")
        if st.station_rated_capacity_kn is not None:
            require_finite_number(
                st.station_rated_capacity_kn,
                f"stations[{idx}].station_rated_capacity_kn",
                min_value=0.0,
                min_inclusive=False,
            )


def evaluate_transfer(
    inp: TransferInput,
    profile: Optional[TransferThresholdProfile] = None,
) -> TransferResult:
    """Deterministically evaluates transfer die stamping physics, synchronization, quality, and OEE."""
    active_profile = default_transfer_profile() if profile is None else profile
    _validate_transfer_profile(active_profile)
    _validate_inputs(inp)

    findings: List[EngineeringFinding] = []
    assessed: List[str] = []
    not_assessed: List[str] = []
    not_applicable: List[str] = []

    # 1. Die protection & transfer safety interlocks (CRITICAL_BLOCK precedence)
    assessed.append("safety:crank_angle_interlock")
    if not inp.crank_angle_interlock_verified:
        findings.append(
            EngineeringFinding(
                code="transfer_crank_angle_interlock_unverified",
                severity="CRITICAL_BLOCK",
                metric="crank_angle_interlock_verified",
                observed_value=False,
                limit_reference="True",
                message="3D transfer-finger crank-angle interlock unverified; immediate die-crash hazard.",
            )
        )

    assessed.append("safety:part_in_station_sensor")
    if inp.part_in_station_sensor_fault:
        findings.append(
            EngineeringFinding(
                code="transfer_part_in_station_sensor_fault",
                severity="CRITICAL_BLOCK",
                metric="part_in_station_sensor_fault",
                observed_value=True,
                limit_reference="False",
                message="Part-in-station die-protection sensor fault detected; stop press to prevent double-hit.",
            )
        )

    assessed.append("safety:finger_clamp_interlock")
    if inp.finger_clamp_fault:
        findings.append(
            EngineeringFinding(
                code="transfer_finger_clamp_fault",
                severity="CRITICAL_BLOCK",
                metric="finger_clamp_fault",
                observed_value=True,
                limit_reference="False",
                message="Transfer-bar finger clamp fault detected; part drop or misfeed risk.",
            )
        )

    assessed.append("safety:double_blank_detection")
    if inp.double_blank_detected:
        findings.append(
            EngineeringFinding(
                code="transfer_double_blank_detected",
                severity="CRITICAL_BLOCK",
                metric="double_blank_detected",
                observed_value=True,
                limit_reference="False",
                message="Double blank detected at transfer press entry; immediate die-overload hazard.",
            )
        )

    # 2. Per-station load & total press load + X-axis bed eccentricity
    station_reports: List[Dict[str, Any]] = []
    total_load_kn = 0.0
    moment_sum_kn_mm = 0.0
    max_station_util: Optional[float] = None

    for st in inp.stations:
        st_load = float(st.measured_load_kn)
        st_x = float(st.x_position_mm)
        total_load_kn += st_load
        moment_sum_kn_mm += st_load * st_x

        st_status = "PASS"
        st_codes: List[str] = []
        st_util: Optional[float] = None

        if st.station_rated_capacity_kn is not None:
            st_util = (st_load / float(st.station_rated_capacity_kn)) * 100.0
            max_station_util = st_util if max_station_util is None else max(max_station_util, st_util)
            assessed.append(f"station:{st.station_id}:load_utilization")
            if st_util > active_profile.station_overload_critical_pct:
                st_status = _merge_status(st_status, "CRITICAL_BLOCK")
                st_codes.append("transfer_station_overload")
                findings.append(
                    EngineeringFinding(
                        code="transfer_station_overload",
                        severity="CRITICAL_BLOCK",
                        metric=f"stations[{st.station_id}].load_utilization_pct",
                        observed_value=round(st_util, 2),
                        limit_reference=f"<= {active_profile.station_overload_critical_pct}% (critical rating)",
                        message=f"Station {st.station_id} load {st_util:.2f}% exceeds {active_profile.station_overload_critical_pct:.1f}% die rating.",
                    )
                )
            elif active_profile.station_load_max_pct.max_value is not None and st_util > active_profile.station_load_max_pct.max_value:
                st_status = _merge_status(st_status, "FAIL")
                st_codes.append("transfer_station_load_limit_exceeded")
                findings.append(
                    EngineeringFinding(
                        code="transfer_station_load_limit_exceeded",
                        severity="FAIL",
                        metric=f"stations[{st.station_id}].load_utilization_pct",
                        observed_value=round(st_util, 2),
                        limit_reference=f"<= {active_profile.station_load_max_pct.max_value}% ({active_profile.station_load_max_pct.validation_status})",
                        message=f"Station {st.station_id} load {st_util:.2f}% exceeds {active_profile.station_load_max_pct.max_value:.1f}% limit.",
                    )
                )
        else:
            not_assessed.append(f"station:{st.station_id}:load_utilization")

        station_reports.append(
            {
                "station_id": st.station_id,
                "operation_type": st.operation_type,
                "status": st_status,
                "finding_codes": st_codes,
                "measured_load_kn": round(st_load, 2),
                "measured_load_metric_tf": round(st_load / KN_PER_METRIC_TF, 2),
                "measured_load_us_stf": round(st_load / KN_PER_US_STF, 2),
                "x_position_mm": round(st_x, 2),
                "station_load_utilization_pct": round(st_util, 2) if st_util is not None else None,
            }
        )

    press_util_pct = (total_load_kn / float(inp.press_rated_capacity_kn)) * 100.0
    assessed.append("press:total_load_utilization")
    if press_util_pct > active_profile.press_overload_critical_pct:
        findings.append(
            EngineeringFinding(
                code="transfer_press_overload",
                severity="CRITICAL_BLOCK",
                metric="press_load_utilization_pct",
                observed_value=round(press_util_pct, 2),
                limit_reference=f"<= {active_profile.press_overload_critical_pct}% (critical rating)",
                message=f"Total transfer press load {total_load_kn:.1f} kN ({press_util_pct:.2f}%) exceeds {active_profile.press_overload_critical_pct:.1f}% press rating.",
            )
        )
    elif active_profile.press_load_max_pct.max_value is not None and press_util_pct > active_profile.press_load_max_pct.max_value:
        findings.append(
            EngineeringFinding(
                code="transfer_press_load_limit_exceeded",
                severity="FAIL",
                metric="press_load_utilization_pct",
                observed_value=round(press_util_pct, 2),
                limit_reference=f"<= {active_profile.press_load_max_pct.max_value}% ({active_profile.press_load_max_pct.validation_status})",
                message=f"Total transfer press load {press_util_pct:.2f}% exceeds {active_profile.press_load_max_pct.max_value:.1f}% continuous operating limit.",
            )
        )

    # Center of pressure & overturning moment
    if total_load_kn > 0.0:
        x_cop_mm: Optional[float] = moment_sum_kn_mm / total_load_kn
        overturning_moment_knm = abs(moment_sum_kn_mm) / 1000.0
        assessed.append("press:center_of_pressure_x")
    else:
        x_cop_mm = None
        overturning_moment_knm = 0.0
        not_applicable.append("press:center_of_pressure_x")

    eccentric_util_pct: Optional[float] = None
    if inp.rated_eccentric_moment_knm is not None:
        eccentric_util_pct = (overturning_moment_knm / float(inp.rated_eccentric_moment_knm)) * 100.0
        assessed.append("press:eccentric_moment_utilization")
        if eccentric_util_pct > active_profile.eccentric_moment_critical_pct:
            findings.append(
                EngineeringFinding(
                    code="transfer_eccentric_moment_overload",
                    severity="CRITICAL_BLOCK",
                    metric="eccentric_moment_utilization_pct",
                    observed_value=round(eccentric_util_pct, 2),
                    limit_reference=f"<= {active_profile.eccentric_moment_critical_pct}% (critical rating)",
                    message=f"Off-center overturning moment {overturning_moment_knm:.1f} kN*m ({eccentric_util_pct:.2f}%) exceeds press gib rating.",
                )
            )
        elif active_profile.eccentric_moment_max_pct.max_value is not None and eccentric_util_pct > active_profile.eccentric_moment_max_pct.max_value:
            findings.append(
                EngineeringFinding(
                    code="transfer_eccentric_moment_limit_exceeded",
                    severity="FAIL",
                    metric="eccentric_moment_utilization_pct",
                    observed_value=round(eccentric_util_pct, 2),
                    limit_reference=f"<= {active_profile.eccentric_moment_max_pct.max_value}% ({active_profile.eccentric_moment_max_pct.validation_status})",
                    message=f"Off-center overturning moment {eccentric_util_pct:.2f}% exceeds {active_profile.eccentric_moment_max_pct.max_value:.1f}% limit; rebalance station layout.",
                )
            )
    else:
        not_assessed.append("press:eccentric_moment_utilization")

    # Optional press work energy
    press_energy_util_pct: Optional[float] = None
    if inp.rated_press_energy_kj is not None and inp.measured_press_energy_kj is not None:
        press_energy_util_pct = (float(inp.measured_press_energy_kj) / float(inp.rated_press_energy_kj)) * 100.0
        assessed.append("press:energy_utilization")
        if active_profile.press_energy_max_pct.max_value is not None and press_energy_util_pct > active_profile.press_energy_max_pct.max_value:
            findings.append(
                EngineeringFinding(
                    code="transfer_press_energy_limit_exceeded",
                    severity="FAIL",
                    metric="press_energy_utilization_pct",
                    observed_value=round(press_energy_util_pct, 2),
                    limit_reference=f"<= {active_profile.press_energy_max_pct.max_value}% ({active_profile.press_energy_max_pct.validation_status})",
                    message=f"Transfer press work energy {press_energy_util_pct:.2f}% exceeds {active_profile.press_energy_max_pct.max_value:.1f}% limit.",
                )
            )
    else:
        not_assessed.append("press:energy_utilization")

    # 3. 3D transfer-bar crank-angle synchronization & pitch accuracy
    cycle_time_s = 60.0 / float(inp.ideal_spm)
    crank_margin_deg = float(inp.available_crank_window_deg) - float(inp.required_transfer_angle_deg)
    crank_margin_s = (crank_margin_deg / 360.0) * cycle_time_s
    assessed.append("transfer:crank_angle_margin")

    if crank_margin_deg < 0.0:
        findings.append(
            EngineeringFinding(
                code="transfer_crank_angle_collision_risk",
                severity="CRITICAL_BLOCK",
                metric="crank_angle_margin_deg",
                observed_value=round(crank_margin_deg, 2),
                limit_reference=">= 0.0 deg (collision boundary)",
                message=f"Required transfer angle {float(inp.required_transfer_angle_deg):.1f} deg exceeds available die-open window {float(inp.available_crank_window_deg):.1f} deg (margin {crank_margin_deg:.2f} deg); collision risk.",
            )
        )
    elif active_profile.crank_angle_margin_min_deg.min_value is not None and crank_margin_deg < active_profile.crank_angle_margin_min_deg.min_value:
        findings.append(
            EngineeringFinding(
                code="transfer_low_crank_angle_margin",
                severity="FAIL",
                metric="crank_angle_margin_deg",
                observed_value=round(crank_margin_deg, 2),
                limit_reference=f">= {active_profile.crank_angle_margin_min_deg.min_value} deg ({active_profile.crank_angle_margin_min_deg.validation_status})",
                message=f"Crank-angle clearance margin {crank_margin_deg:.2f} deg < {active_profile.crank_angle_margin_min_deg.min_value:.1f} deg limit; reduce SPM or optimize transfer cam profile.",
            )
        )

    pitch_err_abs_mm: Optional[float] = None
    pitch_err_rel_pct: Optional[float] = None
    if inp.nominal_transfer_pitch_mm is not None and inp.measured_transfer_pitch_mm is not None:
        pitch_err_abs_mm = abs(float(inp.measured_transfer_pitch_mm) - float(inp.nominal_transfer_pitch_mm))
        pitch_err_rel_pct = (pitch_err_abs_mm / float(inp.nominal_transfer_pitch_mm)) * 100.0
        assessed.append("transfer:pitch_error")
        if active_profile.transfer_pitch_error_max_mm.max_value is not None and pitch_err_abs_mm > active_profile.transfer_pitch_error_max_mm.max_value:
            findings.append(
                EngineeringFinding(
                    code="transfer_pitch_error_exceeded",
                    severity="FAIL",
                    metric="transfer_pitch_error_abs_mm",
                    observed_value=round(pitch_err_abs_mm, 3),
                    limit_reference=f"<= {active_profile.transfer_pitch_error_max_mm.max_value} mm ({active_profile.transfer_pitch_error_max_mm.validation_status})",
                    message=f"Transfer pitch error {pitch_err_abs_mm:.3f} mm ({pitch_err_rel_pct:.3f}%) exceeds {active_profile.transfer_pitch_error_max_mm.max_value:.2f} mm tolerance.",
                )
            )
    else:
        not_assessed.append("transfer:pitch_error")

    # 4. Forming & dimensional quality
    thin_spec = active_profile.thinning_max_pct_by_material[inp.material_family]
    assessed.append("forming:thinning_pct")
    if thin_spec.max_value is not None and float(inp.measured_thinning_pct) > thin_spec.max_value:
        findings.append(
            EngineeringFinding(
                code="transfer_excessive_thinning",
                severity="FAIL",
                metric="measured_thinning_pct",
                observed_value=round(float(inp.measured_thinning_pct), 2),
                limit_reference=f"<= {thin_spec.max_value}% for {inp.material_family} ({thin_spec.validation_status})",
                message=f"Measured thinning {float(inp.measured_thinning_pct):.2f}% exceeds {thin_spec.max_value:.1f}% illustrative limit for {inp.material_family}.",
            )
        )

    assessed.append("forming:fld_safety_margin")
    if active_profile.fld_margin_min_pct.min_value is not None and float(inp.fld_safety_margin_pct) < active_profile.fld_margin_min_pct.min_value:
        findings.append(
            EngineeringFinding(
                code="transfer_low_fld_margin",
                severity="FAIL",
                metric="fld_safety_margin_pct",
                observed_value=round(float(inp.fld_safety_margin_pct), 2),
                limit_reference=f">= {active_profile.fld_margin_min_pct.min_value}% ({active_profile.fld_margin_min_pct.validation_status})",
                message=f"FLD safety margin {float(inp.fld_safety_margin_pct):.2f}% < {active_profile.fld_margin_min_pct.min_value:.1f}%; elevated splitting risk.",
            )
        )

    if inp.measured_springback_deg is not None:
        assessed.append("dimensional:springback_deg")
        if active_profile.springback_max_deg.max_value is not None and float(inp.measured_springback_deg) > active_profile.springback_max_deg.max_value:
            findings.append(
                EngineeringFinding(
                    code="transfer_excessive_springback",
                    severity="FAIL",
                    metric="measured_springback_deg",
                    observed_value=round(float(inp.measured_springback_deg), 2),
                    limit_reference=f"<= {active_profile.springback_max_deg.max_value} deg ({active_profile.springback_max_deg.validation_status})",
                    message=f"Measured springback {float(inp.measured_springback_deg):.2f} deg exceeds {active_profile.springback_max_deg.max_value:.1f} deg limit.",
                )
            )
    else:
        not_assessed.append("dimensional:springback_deg")

    if inp.flange_deviation_mm is not None:
        assessed.append("dimensional:flange_deviation_mm")
        if active_profile.flange_deviation_max_mm.max_value is not None and float(inp.flange_deviation_mm) > active_profile.flange_deviation_max_mm.max_value:
            findings.append(
                EngineeringFinding(
                    code="transfer_flange_deviation",
                    severity="FAIL",
                    metric="flange_deviation_mm",
                    observed_value=round(float(inp.flange_deviation_mm), 3),
                    limit_reference=f"<= {active_profile.flange_deviation_max_mm.max_value} mm ({active_profile.flange_deviation_max_mm.validation_status})",
                    message=f"Flange deviation {float(inp.flange_deviation_mm):.3f} mm exceeds {active_profile.flange_deviation_max_mm.max_value:.2f} mm limit.",
                )
            )
    else:
        not_assessed.append("dimensional:flange_deviation_mm")

    if inp.dimensional_cpk is not None:
        assessed.append("dimensional:cpk")
        cpk = float(inp.dimensional_cpk)
        if cpk < active_profile.cpk_warn_min:
            findings.append(
                EngineeringFinding(
                    code="transfer_low_dimensional_cpk",
                    severity="FAIL",
                    metric="dimensional_cpk",
                    observed_value=round(cpk, 3),
                    limit_reference=f">= {active_profile.cpk_pass_min} PASS, >= {active_profile.cpk_warn_min} WARN ({active_profile.cpk_spec.validation_status})",
                    message=f"Dimensional Cpk {cpk:.3f} < {active_profile.cpk_warn_min:.2f}; process not capable.",
                )
            )
        elif cpk < active_profile.cpk_pass_min:
            findings.append(
                EngineeringFinding(
                    code="transfer_marginal_dimensional_cpk",
                    severity="WARN",
                    metric="dimensional_cpk",
                    observed_value=round(cpk, 3),
                    limit_reference=f">= {active_profile.cpk_pass_min} PASS ({active_profile.cpk_spec.validation_status})",
                    message=f"Dimensional Cpk {cpk:.3f} is marginal (< {active_profile.cpk_pass_min:.2f}); monitor process stability.",
                )
            )
    else:
        not_assessed.append("dimensional:cpk")

    # 5. Production analytics & OEE (consistent Stage 3B basis)
    jph_ideal = float(inp.ideal_spm) * 60.0
    avail = float(inp.availability_ratio)
    qual = float(inp.quality_ratio)
    theoretical_good_jph_at_ideal_speed = jph_ideal * avail * qual

    performance_ratio: Optional[float] = None
    oee_pct: Optional[float] = None
    actual_gross_jph_planned: Optional[float] = None
    actual_good_jph_planned: Optional[float] = None
    production_measurement_status: str

    if inp.actual_gross_jph_running is not None:
        actual_run = float(inp.actual_gross_jph_running)
        raw_perf = actual_run / jph_ideal
        if raw_perf > 1.0:
            performance_ratio = 1.0
            production_measurement_status = "measured_actual_exceeds_ideal_capacity_capped"
            findings.append(
                EngineeringFinding(
                    code="transfer_actual_rate_exceeds_ideal_capacity",
                    severity="WARN",
                    metric="actual_gross_jph_running",
                    observed_value=round(actual_run, 1),
                    limit_reference=f"<= {jph_ideal:.1f} JPH (ideal capacity at {float(inp.ideal_spm):.2f} SPM)",
                    message=f"Measured actual_gross_jph_running ({actual_run:.1f} JPH) exceeds ideal capacity ({jph_ideal:.1f} JPH); performance ratio capped at 1.0.",
                )
            )
        else:
            performance_ratio = raw_perf
            production_measurement_status = "measured_complete"

        actual_gross_jph_planned = actual_run * avail
        actual_good_jph_planned = actual_run * avail * qual
        oee_pct = avail * performance_ratio * qual * 100.0
        assessed.extend(["production:performance_ratio", "production:oee"])

        if active_profile.oee_warn_below_pct.warn_below is not None and oee_pct < active_profile.oee_warn_below_pct.warn_below:
            findings.append(
                EngineeringFinding(
                    code="transfer_low_oee",
                    severity="WARN",
                    metric="oee_pct",
                    observed_value=round(oee_pct, 2),
                    limit_reference=f">= {active_profile.oee_warn_below_pct.warn_below}% ({active_profile.oee_warn_below_pct.validation_status})",
                    message=f"Measured transfer OEE {oee_pct:.2f}% is below {active_profile.oee_warn_below_pct.warn_below:.1f}% advisory target.",
                )
            )
    else:
        production_measurement_status = "incomplete_missing_actual_gross_jph_running"
        not_assessed.extend(["production:performance_ratio", "production:oee"])

    # High-strength advisory review (INFO never downgrades PASS)
    if float(inp.ultimate_tensile_mpa) >= active_profile.high_strength_review_uts_mpa:
        findings.append(
            EngineeringFinding(
                code="high_strength_transfer_review",
                severity="INFO",
                metric="ultimate_tensile_mpa",
                observed_value=float(inp.ultimate_tensile_mpa),
                limit_reference=f">= {active_profile.high_strength_review_uts_mpa} MPa (advisory review)",
                message=f"High-strength sheet (>= {active_profile.high_strength_review_uts_mpa:.0f} MPa UTS): advisory engineering review recommended for springback, die wear, and eccentric load margins.",
            )
        )

    status = "PASS"
    for f in findings:
        if f.severity in _STATUS_SEVERITY:
            status = _merge_status(status, f.severity)

    total_applicable = len(assessed) + len(not_assessed)
    coverage_pct = (len(assessed) / total_applicable * 100.0) if total_applicable > 0 else 100.0
    assessment_coverage = {
        "assessment_coverage_pct": round(coverage_pct, 2),
        "assessed_parameters": assessed,
        "not_assessed_parameters": not_assessed,
        "not_applicable_parameters": not_applicable,
    }

    metrics: Dict[str, Any] = {
        "station_count": len(inp.stations),
        "total_press_load_kn": round(total_load_kn, 2),
        "total_press_load_metric_tf": round(total_load_kn / KN_PER_METRIC_TF, 2),
        "total_press_load_us_stf": round(total_load_kn / KN_PER_US_STF, 2),
        "press_load_utilization_pct": round(press_util_pct, 2),
        "max_station_load_utilization_pct": round(max_station_util, 2) if max_station_util is not None else None,
        "center_of_pressure_x_mm": round(x_cop_mm, 2) if x_cop_mm is not None else None,
        "overturning_moment_x_knm": round(overturning_moment_knm, 2),
        "eccentric_moment_utilization_pct": round(eccentric_util_pct, 2) if eccentric_util_pct is not None else None,
        "press_energy_utilization_pct": round(press_energy_util_pct, 2) if press_energy_util_pct is not None else None,
        "ideal_spm": round(float(inp.ideal_spm), 2),
        "cycle_time_s": round(cycle_time_s, 3),
        "crank_angle_margin_deg": round(crank_margin_deg, 2),
        "crank_angle_margin_s": round(crank_margin_s, 3),
        "transfer_pitch_error_abs_mm": round(pitch_err_abs_mm, 3) if pitch_err_abs_mm is not None else None,
        "transfer_pitch_error_rel_pct": round(pitch_err_rel_pct, 4) if pitch_err_rel_pct is not None else None,
        "ideal_jph": round(jph_ideal, 1),
        "theoretical_good_jph_at_ideal_speed": round(theoretical_good_jph_at_ideal_speed, 1),
        "actual_gross_jph_running": round(float(inp.actual_gross_jph_running), 1) if inp.actual_gross_jph_running is not None else None,
        "actual_gross_jph_planned": round(actual_gross_jph_planned, 1) if actual_gross_jph_planned is not None else None,
        "actual_good_jph_planned": round(actual_good_jph_planned, 1) if actual_good_jph_planned is not None else None,
        "availability_ratio": round(avail, 4),
        "performance_ratio": round(performance_ratio, 4) if performance_ratio is not None else None,
        "quality_ratio": round(qual, 4),
        "oee_pct": round(oee_pct, 2) if oee_pct is not None else None,
        "production_measurement_status": production_measurement_status,
        "measured_thinning_pct": round(float(inp.measured_thinning_pct), 2),
        "fld_safety_margin_pct": round(float(inp.fld_safety_margin_pct), 2),
        "measured_springback_deg": round(float(inp.measured_springback_deg), 2) if inp.measured_springback_deg is not None else None,
        "flange_deviation_mm": round(float(inp.flange_deviation_mm), 3) if inp.flange_deviation_mm is not None else None,
        "dimensional_cpk": round(float(inp.dimensional_cpk), 3) if inp.dimensional_cpk is not None else None,
        "stations": station_reports,
        "assessment_coverage": assessment_coverage,
    }

    provenance = CalculationProvenance(
        module_version=TRANSFER_MODULE_VERSION,
        threshold_profile_version=active_profile.profile_version,
        boundary_convention="inclusive_pass_on_limits_strict_warn_below_economic_critical_block_above_100pct_load_or_moment_or_negative_crank_margin",
        advisory_only=True,
        details={
            "process_classification": "transfer_stamping",
            "material_family": inp.material_family,
            "active_thinning_threshold": {
                "max_value_pct": thin_spec.max_value,
                "validation_status": thin_spec.validation_status,
                "source": thin_spec.source,
            },
            "active_cpk_threshold": {
                "fail_below": active_profile.cpk_warn_min,
                "warn_below": active_profile.cpk_pass_min,
                "spec_min_value": active_profile.cpk_spec.min_value,
                "spec_warn_below": active_profile.cpk_spec.warn_below,
                "validation_status": active_profile.cpk_spec.validation_status,
                "source": active_profile.cpk_spec.source,
            },
            "production_measurement_basis": {
                "actual_gross_jph_running": "measured gross parts per actual operating (running) hour",
                "actual_gross_jph_planned": "actual_gross_jph_running * availability_ratio",
                "actual_good_jph_planned": "actual_gross_jph_running * availability_ratio * quality_ratio",
                "performance_ratio": "min(1.0, actual_gross_jph_running / ideal_jph) when supplied; None when omitted",
                "status": production_measurement_status,
            },
            "canonical_input_units": CANONICAL_INPUT_UNITS,
            "calculation_boundaries": CALCULATION_BOUNDARIES,
            "assessment_completeness": assessment_coverage,
            "input_snapshot": asdict(inp),
        },
    )

    return TransferResult(status=status, metrics=metrics, findings=findings, provenance=provenance)
