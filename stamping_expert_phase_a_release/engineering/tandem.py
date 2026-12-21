"""Stage 3B: Tandem Stamping Process Engineering Calculator (Advisory-Only).

Process Classification:
  Evaluates sequential multi-press tandem stamping operations regardless of press count
  (N >= 2) or station sequence. Does NOT duplicate blanking shear-force/clearance physics
  (see `engineering/blanking.py`).

Explicit Governing Equations, Units & Conversions:
  Unit constants:
    1 kN = 1000 N | 1 metric tf = 9806.65 N (1 tf = 9.80665 kN)
    1 US short tonf = 8896.4432 N (1 stf = 8.8964432 kN) | 1 MPa = 1 N/mm^2

  1. Station load utilization & force conversions (per station i = 1..N):
       U_load,i = (F_peak,i / F_rated,i) * 100                  [%]
       F_tf,i   = (F_peak,i * 1000.0) / 9806.65                 [metric tf]
       F_stf,i  = (F_peak,i * 1000.0) / 8896.4432               [US short tonf]

  2. Station energy utilization (only when both E_work,i and E_rated,i provided):
       U_energy,i = (E_work,i / E_rated,i) * 100                [%]

  3. 4-corner off-center tonnage imbalance & load-cell consistency (per station i):
       F_avg,i    = (sum_{j=1..4} F_c,i,j) / 4                  [kN]
       I_corner,i = (max_j |F_c,i,j - F_avg,i| / F_avg,i) * 100 [%]
       I_sensor,i = (|sum_{j=1..4} F_c,i,j - F_peak,i| / F_peak,i) * 100 [%]
       Zero-load handling:
         - F_peak == 0 and sum(F_c) == 0 -> not applicable (no division by zero)
         - F_peak >  0 and sum(F_c) == 0 -> CRITICAL_BLOCK (sensor dropout)
         - F_peak == 0 and sum(F_c) >  0 -> sensor inconsistency finding AND corner imbalance evaluated

  4. Nominal binder pressure (uniform contact area assumption; NOT local pressure map):
       p_b = (F_cushion * 1000.0) / A_binder                    [MPa]

  5. Cushion-to-draw force ratio (process indicator only; identified by operation_type == "draw"):
       R_cushion = (F_cushion / F_draw_peak) * 100              [%]
       (Primary draw = first station with operation_type == "draw"; not_applicable if none or F_draw_peak == 0.)

  6. Multi-zone cushion imbalance (when M >= 2 zone forces provided):
       F_z,avg = (sum_{m=1..M} F_z,m) / M                       [kN]
       I_zone  = (max_m |F_z,m - F_z,avg| / F_z,avg) * 100      [%]

  7. Inter-press transfer timing margin, radial positioning error & buffer utilization (link k):
       M_xfer,k = T_window,k - T_transfer,k                     [s]
       e_pos,k  = sqrt(dx_k^2 + dy_k^2)                         [mm]
       U_buf,k  = (WIP_k / C_buf,k) * 100                       [%] (informational)
       (Orientation error dtheta_k [deg] evaluated independently.)

  8. Production analytics, bottleneck, balance efficiency & OEE:
       T_bn      = max_{i=1..N} T_c,i                           [s]
       eta_bal   = (sum_{i=1..N} T_c,i / (N * T_bn)) * 100      [%]
       SPM_ideal = 60.0 / T_bn                                  [strokes/min]
       JPH_ideal = 3600.0 / T_bn                                [gross jobs / running hr at ideal speed]
       JPH_good_at_ideal = JPH_ideal * A * Q                    [good jobs / planned hr assuming 100% speed]
       When actual_gross_jph_running (measured gross parts per actual operating hour) is supplied:
         P_raw   = actual_gross_jph_running / JPH_ideal
         P       = min(1.0, P_raw)                              (if P_raw > 1.0, emit rate discrepancy WARN)
         JPH_gross_planned = actual_gross_jph_running * A       [actual gross jobs / planned hr]
         JPH_good_planned  = actual_gross_jph_running * A * Q   [actual good jobs / planned hr]
         OEE     = A * P * Q * 100                              [%]
       When actual_gross_jph_running is omitted (None):
         P, OEE, JPH_gross_planned, and JPH_good_planned are None and recorded in not_assessed_parameters.
       NOTE: cycle_time_s is measured station cycle duration; transfer_time_s is evaluated
       independently against available_window_s and is NOT added to cycle_time_s.

Calculation Boundaries (Documented Limitations):
  - Peak load / rated capacity does not model press tonnage curve vs. slide position.
  - Work energy / rated energy does not establish energy availability throughout the stroke.
  - 4-corner imbalance does not compute center of pressure or OEM-specific eccentric load limits.
  - Nominal binder pressure assumes uniform contact area.
  - Thinning and FLD margin depend on measurement methodology and validated forming limits.
  - Springback is evaluated from measured angular deviation (no springback/compensation solver).
  - Transfer checks do not model full 3D robot trajectories or collision envelopes.
  - Throughput is deterministic steady-state bottleneck analysis (no stochastic breakdowns or micro-stops).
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
    require_positive_int,
)

TANDEM_MODULE_VERSION = "engineering.tandem@5.0.0"
TANDEM_PROFILE_VERSION = "tandem-v5.0-illustrative"

N_PER_KN = 1000.0
N_PER_METRIC_TF = 9806.65
N_PER_US_SHORT_TONF = 8896.4432

VALID_MATERIAL_FAMILIES: Tuple[str, ...] = (
    "mild_steel",
    "hsla",
    "ahss_dp_cp",
    "ahss_uhss_1400plus",
    "aluminum_5xxx_6xxx",
)

VALID_OPERATION_TYPES: Tuple[str, ...] = (
    "draw",
    "trim_pierce",
    "flange",
    "restrike",
    "cam_pierce",
    "form",
)

VALID_SENSOR_DISCREPANCY_SEVERITIES: Tuple[str, ...] = ("WARN", "FAIL", "CRITICAL_BLOCK")

CANONICAL_INPUT_UNITS: Dict[str, str] = {
    "sheet_thickness_mm": "mm",
    "ultimate_tensile_mpa": "MPa",
    "rated_capacity_kn": "kN",
    "measured_peak_load_kn": "kN",
    "corner_loads_kn": "kN",
    "rated_energy_kj": "kJ",
    "measured_work_energy_kj": "kJ",
    "cycle_time_s": "s",
    "transfer_time_s": "s",
    "available_window_s": "s",
    "position_error_x_mm": "mm",
    "position_error_y_mm": "mm",
    "orientation_error_deg": "deg",
    "cushion_force_kn": "kN",
    "binder_contact_area_mm2": "mm^2",
    "cushion_zone_forces_kn": "kN",
    "cushion_zone_rated_kn": "kN",
    "binder_blueing_pct": "%",
    "measured_thinning_pct": "%",
    "fld_safety_margin_pct": "%",
    "draw_in_asymmetry_mm": "mm",
    "measured_springback_deg": "deg",
    "flange_deviation_mm": "mm",
    "dimensional_cpk": "dimensionless",
    "availability_ratio": "operating_time / planned_time [0, 1]",
    "quality_ratio": "good_parts / total_gross_parts [0, 1]",
    "actual_gross_jph_running": "measured gross parts per actual operating hour",
    "target_spm": "planned strokes/min",
}

CALCULATION_BOUNDARIES: Dict[str, str] = {
    "press_capacity": "Peak load / rated capacity does not account for press tonnage capacity vs. slide position.",
    "energy": "Work energy / rated energy does not establish available energy throughout the stroke.",
    "corner_loads": "4-corner imbalance does not compute center of pressure or validate OEM eccentric load limits.",
    "binder_pressure": "Nominal cushion force / contact area assumes uniform contact pressure.",
    "formability": "Measured thinning and FLD margin depend on measurement methodology and validated forming limits.",
    "springback": "Evaluates measured angular deviation; does not model springback or die compensation.",
    "transfer": "Evaluates timing and positioning errors; does not model full robot trajectory or collision envelope.",
    "throughput": "Deterministic steady-state bottleneck model; does not model stochastic breakdowns, starvation, blocking, or micro-stops.",
}

_STATUS_SEVERITY: Dict[str, int] = {
    "PASS": 0,
    "INFO": 0,
    "WARN": 1,
    "FAIL": 2,
    "CRITICAL_BLOCK": 3,
}


def _merge_status(current: str, incoming: str) -> str:
    """Conservatively merges statuses so CRITICAL_BLOCK/FAIL/WARN are never downgraded."""
    return incoming if _STATUS_SEVERITY.get(incoming, 0) > _STATUS_SEVERITY.get(current, 0) else current


@dataclass(frozen=True)
class TandemThresholdProfile:
    """Configurable, transparently sourced threshold profile for tandem stamping."""

    profile_version: str
    station_load_max_pct: ThresholdSpec
    station_overload_critical_pct: float
    station_energy_max_pct: ThresholdSpec
    corner_imbalance_max_pct: ThresholdSpec
    sensor_discrepancy_max_pct: ThresholdSpec
    sensor_discrepancy_severity: str
    cushion_zone_imbalance_max_pct: ThresholdSpec
    cushion_zone_utilization_max_pct: ThresholdSpec
    binder_blueing_min_pct: ThresholdSpec
    transfer_margin_min_s: ThresholdSpec
    transfer_position_error_max_mm: ThresholdSpec
    transfer_orientation_error_max_deg: ThresholdSpec
    thinning_max_pct_by_material: Dict[str, ThresholdSpec]
    fld_margin_min_pct: ThresholdSpec
    draw_in_asymmetry_max_mm: ThresholdSpec
    springback_max_deg: ThresholdSpec
    flange_deviation_max_mm: ThresholdSpec
    cpk_pass_min: float
    cpk_warn_min: float
    cpk_spec: ThresholdSpec
    line_balance_warn_below_pct: ThresholdSpec
    oee_warn_below_pct: ThresholdSpec
    high_strength_review_uts_mpa: float = 780.0


def default_tandem_profile() -> TandemThresholdProfile:
    """Returns the default illustrative tandem stamping threshold profile."""
    return TandemThresholdProfile(
        profile_version=TANDEM_PROFILE_VERSION,
        station_load_max_pct=ThresholdSpec(
            name="station_load_utilization_max_pct",
            unit="%",
            max_value=85.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative press capacity safeguard (<= 85% PASS, > 85% to 100% FAIL, > 100% CRITICAL_BLOCK); validate against press tonnage curve.",
        ),
        station_overload_critical_pct=100.0,
        station_energy_max_pct=ThresholdSpec(
            name="station_energy_utilization_max_pct",
            unit="%",
            max_value=80.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative press flywheel/servo energy safeguard; validate against OEM energy curve.",
        ),
        corner_imbalance_max_pct=ThresholdSpec(
            name="corner_tonnage_imbalance_max_pct",
            unit="%",
            max_value=10.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative 4-point slide off-center load limit; validate against press gib/eccentric rating.",
        ),
        sensor_discrepancy_max_pct=ThresholdSpec(
            name="corner_to_peak_sensor_discrepancy_max_pct",
            unit="%",
            max_value=5.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative load-cell calibration consistency check between 4-corner sum and peak tonnage channel.",
        ),
        sensor_discrepancy_severity="WARN",
        cushion_zone_imbalance_max_pct=ThresholdSpec(
            name="cushion_zone_imbalance_max_pct",
            unit="%",
            max_value=8.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative multi-zone hydraulic/nitrogen cushion balance limit; validate against die tryout map.",
        ),
        cushion_zone_utilization_max_pct=ThresholdSpec(
            name="cushion_zone_utilization_max_pct",
            unit="%",
            max_value=85.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative per-zone cushion capacity safeguard.",
        ),
        binder_blueing_min_pct=ThresholdSpec(
            name="binder_blueing_contact_min_pct",
            unit="%",
            min_value=85.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative die spotting contact threshold aligned with existing plant rulebook.",
        ),
        transfer_margin_min_s=ThresholdSpec(
            name="inter_press_transfer_margin_min_s",
            unit="s",
            min_value=0.25,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative press-to-press transfer timing margin (>= 0.25 s PASS, [0, 0.25) s FAIL, < 0 s CRITICAL_BLOCK).",
        ),
        transfer_position_error_max_mm=ThresholdSpec(
            name="transfer_radial_position_error_max_mm",
            unit="mm",
            max_value=1.5,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative inter-press radial positioning tolerance; validate against die-pilot capture window.",
        ),
        transfer_orientation_error_max_deg=ThresholdSpec(
            name="transfer_orientation_error_max_deg",
            unit="deg",
            max_value=1.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative inter-press angular orientation tolerance; validate against die-gauge pins.",
        ),
        thinning_max_pct_by_material={
            "mild_steel": ThresholdSpec(
                name="thinning_max_pct_mild_steel",
                unit="%",
                max_value=25.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default; validate against material grade FLC and strain path (ASM Handbook Vol. 14B).",
            ),
            "hsla": ThresholdSpec(
                name="thinning_max_pct_hsla",
                unit="%",
                max_value=22.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default; validate against part-specific FLC and plant control plan.",
            ),
            "ahss_dp_cp": ThresholdSpec(
                name="thinning_max_pct_ahss_dp_cp",
                unit="%",
                max_value=18.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default reflecting lower uniform elongation trend in WorldAutoSteel AHSS Guidelines; validate per grade.",
            ),
            "ahss_uhss_1400plus": ThresholdSpec(
                name="thinning_max_pct_ahss_uhss_1400plus",
                unit="%",
                max_value=15.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default reflecting limited stretch-formability in WorldAutoSteel AHSS Guidelines; validate per grade.",
            ),
            "aluminum_5xxx_6xxx": ThresholdSpec(
                name="thinning_max_pct_aluminum_5xxx_6xxx",
                unit="%",
                max_value=20.0,
                boundary_rule="inclusive_pass",
                validation_status="illustrative_default",
                source="Illustrative default; validate per alloy temper and lubricant spec.",
            ),
        },
        fld_margin_min_pct=ThresholdSpec(
            name="fld_safety_margin_min_pct",
            unit="%",
            min_value=15.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative forming-limit safety margin; validate against strain-grid/AutoForm buyoff.",
        ),
        draw_in_asymmetry_max_mm=ThresholdSpec(
            name="draw_in_asymmetry_max_mm",
            unit="mm",
            max_value=3.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative binder draw-in balance tolerance; validate against panel draw-in map.",
        ),
        springback_max_deg=ThresholdSpec(
            name="measured_springback_max_deg",
            unit="deg",
            max_value=2.0,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative angular springback limit; validate against GD&T drawing callout.",
        ),
        flange_deviation_max_mm=ThresholdSpec(
            name="flange_deviation_max_mm",
            unit="mm",
            max_value=0.50,
            boundary_rule="inclusive_pass",
            validation_status="illustrative_default",
            source="Illustrative BIW flange dimensional tolerance; validate against VSE/CMM buyoff.",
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
        line_balance_warn_below_pct=ThresholdSpec(
            name="line_balance_efficiency_warn_below_pct",
            unit="%",
            warn_below=85.0,
            boundary_rule="strict_warn_below",
            validation_status="illustrative_default",
            source="Illustrative economic throughput advisory; never triggers a safety block.",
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


def _validate_tandem_profile(profile: TandemThresholdProfile) -> None:
    """Strictly validates a TandemThresholdProfile before any engineering calculations run."""
    if not isinstance(profile, TandemThresholdProfile):
        raise TypeError(f"profile must be a TandemThresholdProfile; got {type(profile).__name__}.")
    if not isinstance(profile.profile_version, str) or not profile.profile_version.strip():
        raise ValueError("profile.profile_version must be a non-empty string.")

    # Critical overload safeguard cannot exceed 100% rated capacity
    crit_load = require_finite_number(
        profile.station_overload_critical_pct,
        "profile.station_overload_critical_pct",
        min_value=0.0,
        min_inclusive=False,
        max_value=100.0,
    )
    st_load = _require_threshold_spec(profile.station_load_max_pct, "station_load_max_pct")
    require_finite_number(
        st_load.max_value,
        "profile.station_load_max_pct.max_value",
        min_value=0.0,
        min_inclusive=False,
        max_value=crit_load,
    )

    st_energy = _require_threshold_spec(profile.station_energy_max_pct, "station_energy_max_pct")
    require_finite_number(st_energy.max_value, "profile.station_energy_max_pct.max_value", min_value=0.0, min_inclusive=False, max_value=100.0)

    corner = _require_threshold_spec(profile.corner_imbalance_max_pct, "corner_imbalance_max_pct")
    require_finite_number(corner.max_value, "profile.corner_imbalance_max_pct.max_value", min_value=0.0, min_inclusive=False, max_value=100.0)

    sensor = _require_threshold_spec(profile.sensor_discrepancy_max_pct, "sensor_discrepancy_max_pct")
    require_finite_number(sensor.max_value, "profile.sensor_discrepancy_max_pct.max_value", min_value=0.0, min_inclusive=False, max_value=100.0)

    if not isinstance(profile.sensor_discrepancy_severity, str) or profile.sensor_discrepancy_severity not in VALID_SENSOR_DISCREPANCY_SEVERITIES:
        raise ValueError(
            f"profile.sensor_discrepancy_severity must be one of {VALID_SENSOR_DISCREPANCY_SEVERITIES}; got {profile.sensor_discrepancy_severity!r}."
        )

    cz_imb = _require_threshold_spec(profile.cushion_zone_imbalance_max_pct, "cushion_zone_imbalance_max_pct")
    require_finite_number(cz_imb.max_value, "profile.cushion_zone_imbalance_max_pct.max_value", min_value=0.0, min_inclusive=False, max_value=100.0)

    cz_util = _require_threshold_spec(profile.cushion_zone_utilization_max_pct, "cushion_zone_utilization_max_pct")
    require_finite_number(cz_util.max_value, "profile.cushion_zone_utilization_max_pct.max_value", min_value=0.0, min_inclusive=False, max_value=100.0)

    blue = _require_threshold_spec(profile.binder_blueing_min_pct, "binder_blueing_min_pct")
    require_finite_number(blue.min_value, "profile.binder_blueing_min_pct.min_value", min_value=0.0, max_value=100.0)

    # Transfer margin minimum cannot weaken below physical interference boundary (0.0 s)
    xfer_m = _require_threshold_spec(profile.transfer_margin_min_s, "transfer_margin_min_s")
    require_finite_number(xfer_m.min_value, "profile.transfer_margin_min_s.min_value", min_value=0.0)

    xfer_p = _require_threshold_spec(profile.transfer_position_error_max_mm, "transfer_position_error_max_mm")
    require_finite_number(xfer_p.max_value, "profile.transfer_position_error_max_mm.max_value", min_value=0.0, min_inclusive=False)

    xfer_o = _require_threshold_spec(profile.transfer_orientation_error_max_deg, "transfer_orientation_error_max_deg")
    require_finite_number(xfer_o.max_value, "profile.transfer_orientation_error_max_deg.max_value", min_value=0.0, min_inclusive=False)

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

    draw_in = _require_threshold_spec(profile.draw_in_asymmetry_max_mm, "draw_in_asymmetry_max_mm")
    require_finite_number(draw_in.max_value, "profile.draw_in_asymmetry_max_mm.max_value", min_value=0.0, min_inclusive=False)

    sb = _require_threshold_spec(profile.springback_max_deg, "springback_max_deg")
    require_finite_number(sb.max_value, "profile.springback_max_deg.max_value", min_value=0.0, min_inclusive=False)

    flange = _require_threshold_spec(profile.flange_deviation_max_mm, "flange_deviation_max_mm")
    require_finite_number(flange.max_value, "profile.flange_deviation_max_mm.max_value", min_value=0.0, min_inclusive=False)

    cpk_warn = require_finite_number(profile.cpk_warn_min, "profile.cpk_warn_min", min_value=0.0, min_inclusive=False)
    cpk_pass = require_finite_number(profile.cpk_pass_min, "profile.cpk_pass_min", min_value=cpk_warn)
    cpk_spec = _require_threshold_spec(profile.cpk_spec, "cpk_spec")
    cpk_spec_min = require_finite_number(
        cpk_spec.min_value,
        "profile.cpk_spec.min_value",
        min_value=0.0,
        min_inclusive=False,
    )
    cpk_spec_warn = require_finite_number(
        cpk_spec.warn_below,
        "profile.cpk_spec.warn_below",
        min_value=0.0,
        min_inclusive=False,
    )
    if cpk_spec.max_value is not None:
        require_finite_number(
            cpk_spec.max_value,
            "profile.cpk_spec.max_value",
            min_value=cpk_pass,
        )
    if not math.isclose(cpk_spec_min, cpk_warn, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError(
            f"profile.cpk_spec.min_value ({cpk_spec_min}) must match profile.cpk_warn_min ({cpk_warn}) "
            "so provenance metadata agrees with the FAIL decision boundary."
        )
    if not math.isclose(cpk_spec_warn, cpk_pass, rel_tol=0.0, abs_tol=1e-12):
        raise ValueError(
            f"profile.cpk_spec.warn_below ({cpk_spec_warn}) must match profile.cpk_pass_min ({cpk_pass}) "
            "so provenance metadata agrees with the PASS/WARN decision boundary."
        )

    lb = _require_threshold_spec(profile.line_balance_warn_below_pct, "line_balance_warn_below_pct")
    require_finite_number(lb.warn_below, "profile.line_balance_warn_below_pct.warn_below", min_value=0.0, max_value=100.0)

    oee = _require_threshold_spec(profile.oee_warn_below_pct, "oee_warn_below_pct")
    require_finite_number(oee.warn_below, "profile.oee_warn_below_pct.warn_below", min_value=0.0, max_value=100.0)

    require_finite_number(profile.high_strength_review_uts_mpa, "profile.high_strength_review_uts_mpa", min_value=0.0, min_inclusive=False)


@dataclass(frozen=True)
class TandemStationInput:
    """Validated per-press station input contract."""

    station_id: str
    operation_type: str
    rated_capacity_kn: float
    measured_peak_load_kn: float
    corner_loads_kn: Tuple[float, float, float, float]
    cycle_time_s: float
    rated_energy_kj: Optional[float] = None
    measured_work_energy_kj: Optional[float] = None


@dataclass(frozen=True)
class InterPressTransferInput:
    """Validated inter-press transfer link contract between adjacent stations."""

    from_station_id: str
    to_station_id: str
    transfer_time_s: float
    available_window_s: float
    position_error_x_mm: float
    position_error_y_mm: float
    orientation_error_deg: float
    buffer_wip_count: int = 0
    buffer_capacity: int = 1


@dataclass(frozen=True)
class TandemInput:
    """Validated process-level input contract for tandem stamping evaluation."""

    material_family: str
    sheet_thickness_mm: float
    ultimate_tensile_mpa: float
    stations: Tuple[TandemStationInput, ...]
    transfers: Tuple[InterPressTransferInput, ...]
    cushion_force_kn: float
    binder_contact_area_mm2: float
    measured_thinning_pct: float
    fld_safety_margin_pct: float
    double_blank_sensor_bypassed: bool
    availability_ratio: float
    quality_ratio: float
    part_in_die_sensor_fault: bool = False
    transfer_interlock_fault: bool = False
    cushion_zone_forces_kn: Optional[Tuple[float, ...]] = None
    cushion_zone_rated_kn: Optional[Tuple[float, ...]] = None
    binder_blueing_pct: Optional[float] = None
    draw_in_asymmetry_mm: Optional[float] = None
    class_a_cosmetic_defect: Optional[str] = None
    measured_springback_deg: Optional[float] = None
    flange_deviation_mm: Optional[float] = None
    dimensional_cpk: Optional[float] = None
    actual_gross_jph_running: Optional[float] = None
    target_spm: Optional[float] = None


@dataclass(frozen=True)
class TandemResult:
    """Structured advisory output with station/transfer diagnostics, coverage, findings, and provenance."""

    status: str  # "PASS", "WARN", "FAIL", "CRITICAL_BLOCK"
    metrics: Dict[str, Any]
    findings: List[EngineeringFinding]
    provenance: CalculationProvenance


def _validate_inputs(inp: TandemInput) -> None:
    """Performs strict type, finiteness, sequence, and physical-domain validation."""
    if not isinstance(inp, TandemInput):
        raise TypeError(f"inp must be a TandemInput; got {type(inp).__name__}.")

    if not isinstance(inp.material_family, str) or inp.material_family not in VALID_MATERIAL_FAMILIES:
        raise ValueError(f"material_family must be one of {VALID_MATERIAL_FAMILIES}; got {inp.material_family!r}.")

    require_finite_number(inp.sheet_thickness_mm, "sheet_thickness_mm", min_value=0.2, max_value=12.0)
    require_finite_number(inp.ultimate_tensile_mpa, "ultimate_tensile_mpa", min_value=100.0, max_value=2200.0)
    require_finite_number(inp.cushion_force_kn, "cushion_force_kn", min_value=0.0)
    require_finite_number(inp.binder_contact_area_mm2, "binder_contact_area_mm2", min_value=0.0, min_inclusive=False)
    require_finite_number(inp.measured_thinning_pct, "measured_thinning_pct", min_value=0.0, max_value=100.0, max_inclusive=False)
    require_finite_number(inp.fld_safety_margin_pct, "fld_safety_margin_pct")
    require_finite_number(inp.availability_ratio, "availability_ratio", min_value=0.0, max_value=1.0)
    require_finite_number(inp.quality_ratio, "quality_ratio", min_value=0.0, max_value=1.0)

    require_bool(inp.double_blank_sensor_bypassed, "double_blank_sensor_bypassed")
    require_bool(inp.part_in_die_sensor_fault, "part_in_die_sensor_fault")
    require_bool(inp.transfer_interlock_fault, "transfer_interlock_fault")

    # Optional scalar validations (validated just as strictly when provided)
    if inp.binder_blueing_pct is not None:
        require_finite_number(inp.binder_blueing_pct, "binder_blueing_pct", min_value=0.0, max_value=100.0)
    if inp.draw_in_asymmetry_mm is not None:
        require_finite_number(inp.draw_in_asymmetry_mm, "draw_in_asymmetry_mm", min_value=0.0)
    if inp.class_a_cosmetic_defect is not None and not isinstance(inp.class_a_cosmetic_defect, str):
        raise TypeError(f"class_a_cosmetic_defect must be str or None; got {type(inp.class_a_cosmetic_defect).__name__}.")
    if inp.measured_springback_deg is not None:
        require_finite_number(inp.measured_springback_deg, "measured_springback_deg", min_value=0.0)
    if inp.flange_deviation_mm is not None:
        require_finite_number(inp.flange_deviation_mm, "flange_deviation_mm", min_value=0.0)
    if inp.dimensional_cpk is not None:
        require_finite_number(inp.dimensional_cpk, "dimensional_cpk", min_value=0.0)
    if inp.actual_gross_jph_running is not None:
        require_finite_number(inp.actual_gross_jph_running, "actual_gross_jph_running", min_value=0.0)
    if inp.target_spm is not None:
        require_finite_number(inp.target_spm, "target_spm", min_value=0.0, min_inclusive=False)

    # Cushion zone validation
    if inp.cushion_zone_forces_kn is not None:
        if not isinstance(inp.cushion_zone_forces_kn, tuple):
            raise TypeError(f"cushion_zone_forces_kn must be a tuple of floats; got {type(inp.cushion_zone_forces_kn).__name__}.")
        if len(inp.cushion_zone_forces_kn) < 2:
            raise ValueError("cushion_zone_forces_kn must contain at least 2 zones when provided.")
        for idx, zf in enumerate(inp.cushion_zone_forces_kn):
            require_finite_number(zf, f"cushion_zone_forces_kn[{idx}]", min_value=0.0, min_inclusive=True)

    if inp.cushion_zone_rated_kn is not None:
        if inp.cushion_zone_forces_kn is None:
            raise ValueError("cushion_zone_rated_kn requires cushion_zone_forces_kn to be provided.")
        if not isinstance(inp.cushion_zone_rated_kn, tuple):
            raise TypeError(f"cushion_zone_rated_kn must be a tuple of floats; got {type(inp.cushion_zone_rated_kn).__name__}.")
        if len(inp.cushion_zone_rated_kn) != len(inp.cushion_zone_forces_kn):
            raise ValueError("cushion_zone_rated_kn length must match cushion_zone_forces_kn length.")
        for idx, zr in enumerate(inp.cushion_zone_rated_kn):
            require_finite_number(zr, f"cushion_zone_rated_kn[{idx}]", min_value=0.0, min_inclusive=False)

    # Stations tuple validation
    if not isinstance(inp.stations, tuple):
        raise TypeError(f"stations must be an immutable tuple of TandemStationInput; got {type(inp.stations).__name__}.")
    if len(inp.stations) < 2:
        raise ValueError(f"stations must contain at least 2 presses for a tandem process; got {len(inp.stations)}.")

    seen_ids = set()
    station_ids: List[str] = []
    for idx, st in enumerate(inp.stations):
        if not isinstance(st, TandemStationInput):
            raise TypeError(f"stations[{idx}] must be a TandemStationInput; got {type(st).__name__}.")
        if not isinstance(st.station_id, str) or not st.station_id.strip():
            raise ValueError(f"stations[{idx}].station_id must be a non-empty string.")
        if st.station_id in seen_ids:
            raise ValueError(f"Duplicate station_id detected: {st.station_id!r}.")
        seen_ids.add(st.station_id)
        station_ids.append(st.station_id)

        if not isinstance(st.operation_type, str) or st.operation_type not in VALID_OPERATION_TYPES:
            raise ValueError(
                f"stations[{idx}].operation_type must be one of {VALID_OPERATION_TYPES}; got {st.operation_type!r}."
            )
        require_finite_number(st.rated_capacity_kn, f"stations[{idx}].rated_capacity_kn", min_value=0.0, min_inclusive=False)
        require_finite_number(st.measured_peak_load_kn, f"stations[{idx}].measured_peak_load_kn", min_value=0.0)
        require_finite_number(st.cycle_time_s, f"stations[{idx}].cycle_time_s", min_value=0.0, min_inclusive=False)

        if not isinstance(st.corner_loads_kn, tuple) or len(st.corner_loads_kn) != 4:
            raise TypeError(f"stations[{idx}].corner_loads_kn must be a 4-tuple of finite nonnegative numbers.")
        for c_idx, c_val in enumerate(st.corner_loads_kn):
            require_finite_number(c_val, f"stations[{idx}].corner_loads_kn[{c_idx}]", min_value=0.0)

        if st.rated_energy_kj is not None:
            require_finite_number(st.rated_energy_kj, f"stations[{idx}].rated_energy_kj", min_value=0.0, min_inclusive=False)
        if st.measured_work_energy_kj is not None:
            require_finite_number(st.measured_work_energy_kj, f"stations[{idx}].measured_work_energy_kj", min_value=0.0)

    # Transfers tuple validation
    if not isinstance(inp.transfers, tuple):
        raise TypeError(f"transfers must be an immutable tuple of InterPressTransferInput; got {type(inp.transfers).__name__}.")
    expected_links = len(inp.stations) - 1
    if len(inp.transfers) != expected_links:
        raise ValueError(f"transfers must contain exactly N-1 ({expected_links}) links; got {len(inp.transfers)}.")

    for k, tr in enumerate(inp.transfers):
        if not isinstance(tr, InterPressTransferInput):
            raise TypeError(f"transfers[{k}] must be an InterPressTransferInput; got {type(tr).__name__}.")
        exp_from, exp_to = station_ids[k], station_ids[k + 1]
        if tr.from_station_id != exp_from or tr.to_station_id != exp_to:
            raise ValueError(
                f"transfers[{k}] must connect adjacent stations ({exp_from!r} -> {exp_to!r}); "
                f"got ({tr.from_station_id!r} -> {tr.to_station_id!r})."
            )
        require_finite_number(tr.transfer_time_s, f"transfers[{k}].transfer_time_s", min_value=0.0, min_inclusive=False)
        require_finite_number(tr.available_window_s, f"transfers[{k}].available_window_s", min_value=0.0, min_inclusive=False)
        require_finite_number(tr.position_error_x_mm, f"transfers[{k}].position_error_x_mm", min_value=0.0)
        require_finite_number(tr.position_error_y_mm, f"transfers[{k}].position_error_y_mm", min_value=0.0)
        require_finite_number(tr.orientation_error_deg, f"transfers[{k}].orientation_error_deg", min_value=0.0)

        if isinstance(tr.buffer_wip_count, bool) or not isinstance(tr.buffer_wip_count, int):
            raise TypeError(f"transfers[{k}].buffer_wip_count must be an integer (not bool); got {type(tr.buffer_wip_count).__name__}.")
        if tr.buffer_wip_count < 0:
            raise ValueError(f"transfers[{k}].buffer_wip_count must be >= 0; got {tr.buffer_wip_count}.")
        cap = require_positive_int(tr.buffer_capacity, f"transfers[{k}].buffer_capacity", min_value=1)
        if tr.buffer_wip_count > cap:
            raise ValueError(
                f"transfers[{k}].buffer_wip_count ({tr.buffer_wip_count}) exceeds buffer_capacity ({cap})."
            )


def evaluate_tandem(
    inp: TandemInput,
    profile: Optional[TandemThresholdProfile] = None,
) -> TandemResult:
    """Evaluates tandem stamping physics, transfer sync, forming quality, and production analytics."""
    active_profile = profile if profile is not None else default_tandem_profile()
    _validate_tandem_profile(active_profile)
    _validate_inputs(inp)

    findings: List[EngineeringFinding] = []
    assessed: List[str] = []
    not_assessed: List[str] = []
    not_applicable: List[str] = []

    # 1. Die protection & physical safety interlocks FIRST
    assessed.extend(
        [
            "die_protection:double_blank_sensor",
            "die_protection:part_in_die_sensor",
            "die_protection:transfer_interlock",
        ]
    )
    if inp.double_blank_sensor_bypassed:
        findings.append(
            EngineeringFinding(
                code="tandem_double_blank_sensor_bypassed",
                severity="CRITICAL_BLOCK",
                metric="double_blank_sensor_bypassed",
                observed_value=True,
                limit_reference="False",
                message="Destacker double-blank sensor bypassed; immediate die-crash hazard.",
            )
        )
    if inp.part_in_die_sensor_fault:
        findings.append(
            EngineeringFinding(
                code="tandem_part_in_die_sensor_fault",
                severity="CRITICAL_BLOCK",
                metric="part_in_die_sensor_fault",
                observed_value=True,
                limit_reference="False",
                message="Part-in-die die-protection sensor fault detected; stop press cycle and inspect die cavity.",
            )
        )
    if inp.transfer_interlock_fault:
        findings.append(
            EngineeringFinding(
                code="tandem_transfer_interlock_fault",
                severity="CRITICAL_BLOCK",
                metric="transfer_interlock_fault",
                observed_value=True,
                limit_reference="False",
                message="Inter-press transfer synchronization interlock fault detected; hard-block line run.",
            )
        )

    # 2. Station-level physics (evaluate EVERY station; never short-circuit)
    station_reports: List[Dict[str, Any]] = []
    max_load_util = 0.0
    max_energy_util: Optional[float] = None
    max_corner_imb: Optional[float] = None

    for st in inp.stations:
        sid = st.station_id
        st_status = "PASS"
        st_codes: List[str] = []
        peak_kn = float(st.measured_peak_load_kn)
        rated_kn = float(st.rated_capacity_kn)
        u_load = (peak_kn / rated_kn) * 100.0
        peak_tf = (peak_kn * N_PER_KN) / N_PER_METRIC_TF
        peak_stf = (peak_kn * N_PER_KN) / N_PER_US_SHORT_TONF
        max_load_util = max(max_load_util, u_load)

        assessed.append(f"station:{sid}:load_utilization")
        if u_load > active_profile.station_overload_critical_pct:
            st_status = _merge_status(st_status, "CRITICAL_BLOCK")
            st_codes.append("tandem_station_press_overload")
            findings.append(
                EngineeringFinding(
                    code="tandem_station_press_overload",
                    severity="CRITICAL_BLOCK",
                    metric=f"station:{sid}:load_utilization_pct",
                    observed_value=round(u_load, 2),
                    limit_reference=f"<= {active_profile.station_overload_critical_pct}% (critical overload limit)",
                    message=f"Station {sid} load utilization {u_load:.2f}% exceeds 100% rated press capacity ({peak_kn:.1f} kN > {rated_kn:.1f} kN).",
                )
            )
        elif active_profile.station_load_max_pct.max_value is not None and u_load > active_profile.station_load_max_pct.max_value:
            st_status = _merge_status(st_status, "FAIL")
            st_codes.append("tandem_station_load_limit_exceeded")
            findings.append(
                EngineeringFinding(
                    code="tandem_station_load_limit_exceeded",
                    severity="FAIL",
                    metric=f"station:{sid}:load_utilization_pct",
                    observed_value=round(u_load, 2),
                    limit_reference=f"<= {active_profile.station_load_max_pct.max_value}% ({active_profile.station_load_max_pct.validation_status})",
                    message=f"Station {sid} load utilization {u_load:.2f}% exceeds {active_profile.station_load_max_pct.max_value:.1f}% advisory limit.",
                )
            )

        # Station energy utilization (only when both rated and measured work energy provided)
        u_energy: Optional[float] = None
        if st.rated_energy_kj is not None and st.measured_work_energy_kj is not None:
            u_energy = (float(st.measured_work_energy_kj) / float(st.rated_energy_kj)) * 100.0
            max_energy_util = u_energy if max_energy_util is None else max(max_energy_util, u_energy)
            assessed.append(f"station:{sid}:energy_utilization")
            if active_profile.station_energy_max_pct.max_value is not None and u_energy > active_profile.station_energy_max_pct.max_value:
                st_status = _merge_status(st_status, "FAIL")
                st_codes.append("tandem_station_energy_limit_exceeded")
                findings.append(
                    EngineeringFinding(
                        code="tandem_station_energy_limit_exceeded",
                        severity="FAIL",
                        metric=f"station:{sid}:energy_utilization_pct",
                        observed_value=round(u_energy, 2),
                        limit_reference=f"<= {active_profile.station_energy_max_pct.max_value}% ({active_profile.station_energy_max_pct.validation_status})",
                        message=f"Station {sid} energy utilization {u_energy:.2f}% exceeds {active_profile.station_energy_max_pct.max_value:.1f}% limit.",
                    )
                )
        else:
            not_assessed.append(f"station:{sid}:energy_utilization")

        # 4-corner tonnage imbalance & load-cell consistency (explicit zero-load rules)
        corners = [float(c) for c in st.corner_loads_kn]
        corner_sum = sum(corners)
        corner_imb: Optional[float] = None
        sensor_disc: Optional[float] = None

        if peak_kn == 0.0 and corner_sum == 0.0:
            not_applicable.append(f"station:{sid}:corner_imbalance")
            not_applicable.append(f"station:{sid}:sensor_consistency")
        elif peak_kn > 0.0 and corner_sum == 0.0:
            assessed.append(f"station:{sid}:sensor_consistency")
            not_applicable.append(f"station:{sid}:corner_imbalance")
            sensor_disc = 100.0
            st_status = _merge_status(st_status, "CRITICAL_BLOCK")
            st_codes.append("tandem_corner_load_sensor_dropout")
            findings.append(
                EngineeringFinding(
                    code="tandem_corner_load_sensor_dropout",
                    severity="CRITICAL_BLOCK",
                    metric=f"station:{sid}:corner_loads_kn",
                    observed_value={"peak_kn": peak_kn, "corner_sum_kn": 0.0},
                    limit_reference="corner_sum > 0 when peak_load > 0",
                    message=f"Station {sid} reports peak load {peak_kn:.1f} kN with zero 4-corner load-cell sum; tonnage monitoring fault.",
                )
            )
        elif peak_kn == 0.0 and corner_sum > 0.0:
            assessed.append(f"station:{sid}:sensor_consistency")
            assessed.append(f"station:{sid}:corner_imbalance")
            f_avg = corner_sum / 4.0
            corner_imb = (max(abs(c - f_avg) for c in corners) / f_avg) * 100.0
            max_corner_imb = corner_imb if max_corner_imb is None else max(max_corner_imb, corner_imb)

            sev = active_profile.sensor_discrepancy_severity
            st_status = _merge_status(st_status, sev)
            st_codes.append("tandem_peak_sensor_inconsistency")
            findings.append(
                EngineeringFinding(
                    code="tandem_peak_sensor_inconsistency",
                    severity=sev,
                    metric=f"station:{sid}:sensor_consistency",
                    observed_value={"peak_kn": 0.0, "corner_sum_kn": round(corner_sum, 2)},
                    limit_reference="peak_load and corner_sum must agree",
                    message=f"Station {sid} reports zero peak load while 4-corner load-cell sum is {corner_sum:.1f} kN; verify tonnage sensor calibration.",
                )
            )

            # Independently evaluate corner imbalance in the zero-peak / nonzero-corner branch
            if active_profile.corner_imbalance_max_pct.max_value is not None and corner_imb > active_profile.corner_imbalance_max_pct.max_value:
                st_status = _merge_status(st_status, "FAIL")
                st_codes.append("tandem_corner_tonnage_imbalance")
                findings.append(
                    EngineeringFinding(
                        code="tandem_corner_tonnage_imbalance",
                        severity="FAIL",
                        metric=f"station:{sid}:corner_imbalance_pct",
                        observed_value=round(corner_imb, 2),
                        limit_reference=f"<= {active_profile.corner_imbalance_max_pct.max_value}% ({active_profile.corner_imbalance_max_pct.validation_status})",
                        message=f"Station {sid} 4-corner tonnage imbalance {corner_imb:.2f}% exceeds {active_profile.corner_imbalance_max_pct.max_value:.1f}% limit; inspect die centering and shut height.",
                    )
                )
        else:
            # peak_kn > 0 and corner_sum > 0
            f_avg = corner_sum / 4.0
            corner_imb = (max(abs(c - f_avg) for c in corners) / f_avg) * 100.0
            sensor_disc = (abs(corner_sum - peak_kn) / peak_kn) * 100.0
            max_corner_imb = corner_imb if max_corner_imb is None else max(max_corner_imb, corner_imb)
            assessed.append(f"station:{sid}:corner_imbalance")
            assessed.append(f"station:{sid}:sensor_consistency")

            if active_profile.corner_imbalance_max_pct.max_value is not None and corner_imb > active_profile.corner_imbalance_max_pct.max_value:
                st_status = _merge_status(st_status, "FAIL")
                st_codes.append("tandem_corner_tonnage_imbalance")
                findings.append(
                    EngineeringFinding(
                        code="tandem_corner_tonnage_imbalance",
                        severity="FAIL",
                        metric=f"station:{sid}:corner_imbalance_pct",
                        observed_value=round(corner_imb, 2),
                        limit_reference=f"<= {active_profile.corner_imbalance_max_pct.max_value}% ({active_profile.corner_imbalance_max_pct.validation_status})",
                        message=f"Station {sid} 4-corner tonnage imbalance {corner_imb:.2f}% exceeds {active_profile.corner_imbalance_max_pct.max_value:.1f}% limit; inspect die centering and shut height.",
                    )
                )

            if active_profile.sensor_discrepancy_max_pct.max_value is not None and sensor_disc > active_profile.sensor_discrepancy_max_pct.max_value:
                sev = active_profile.sensor_discrepancy_severity
                st_status = _merge_status(st_status, sev)
                st_codes.append("tandem_corner_sensor_discrepancy")
                findings.append(
                    EngineeringFinding(
                        code="tandem_corner_sensor_discrepancy",
                        severity=sev,
                        metric=f"station:{sid}:sensor_discrepancy_pct",
                        observed_value=round(sensor_disc, 2),
                        limit_reference=f"<= {active_profile.sensor_discrepancy_max_pct.max_value}% ({active_profile.sensor_discrepancy_max_pct.validation_status})",
                        message=f"Station {sid} 4-corner sum ({corner_sum:.1f} kN) deviates {sensor_disc:.2f}% from peak channel ({peak_kn:.1f} kN); audit load-cell calibration.",
                    )
                )

        station_reports.append(
            {
                "station_id": sid,
                "operation_type": st.operation_type,
                "status": st_status,
                "finding_codes": st_codes,
                "rated_capacity_kn": round(rated_kn, 2),
                "measured_peak_load_kn": round(peak_kn, 2),
                "measured_peak_load_metric_tf": round(peak_tf, 2),
                "measured_peak_load_us_stf": round(peak_stf, 2),
                "load_utilization_pct": round(u_load, 2),
                "energy_utilization_pct": round(u_energy, 2) if u_energy is not None else None,
                "corner_imbalance_pct": round(corner_imb, 2) if corner_imb is not None else None,
                "sensor_discrepancy_pct": round(sensor_disc, 2) if sensor_disc is not None else None,
                "cycle_time_s": round(float(st.cycle_time_s), 3),
            }
        )

    # 3. Inter-press transfer synchronization, positioning & buffers
    transfer_reports: List[Dict[str, Any]] = []
    min_xfer_margin: Optional[float] = None
    max_pos_err = 0.0
    max_orient_err = 0.0

    for tr in inp.transfers:
        link_id = f"{tr.from_station_id}->{tr.to_station_id}"
        tr_status = "PASS"
        tr_codes: List[str] = []
        margin_s = float(tr.available_window_s) - float(tr.transfer_time_s)
        pos_err_mm = math.hypot(float(tr.position_error_x_mm), float(tr.position_error_y_mm))
        orient_deg = float(tr.orientation_error_deg)
        buf_util_pct = (tr.buffer_wip_count / tr.buffer_capacity) * 100.0

        min_xfer_margin = margin_s if min_xfer_margin is None else min(min_xfer_margin, margin_s)
        max_pos_err = max(max_pos_err, pos_err_mm)
        max_orient_err = max(max_orient_err, orient_deg)

        assessed.extend(
            [
                f"transfer:{link_id}:timing_margin",
                f"transfer:{link_id}:position_error",
                f"transfer:{link_id}:orientation_error",
                f"transfer:{link_id}:buffer_utilization",
            ]
        )

        if margin_s < 0.0:
            tr_status = _merge_status(tr_status, "CRITICAL_BLOCK")
            tr_codes.append("tandem_transfer_negative_margin")
            findings.append(
                EngineeringFinding(
                    code="tandem_transfer_negative_margin",
                    severity="CRITICAL_BLOCK",
                    metric=f"transfer:{link_id}:margin_s",
                    observed_value=round(margin_s, 3),
                    limit_reference=">= 0.0 s (physical interference boundary)",
                    message=f"Transfer {link_id} duration {tr.transfer_time_s:.3f} s exceeds available press window {tr.available_window_s:.3f} s (margin {margin_s:.3f} s); collision risk.",
                )
            )
        elif active_profile.transfer_margin_min_s.min_value is not None and margin_s < active_profile.transfer_margin_min_s.min_value:
            tr_status = _merge_status(tr_status, "FAIL")
            tr_codes.append("tandem_transfer_low_timing_margin")
            findings.append(
                EngineeringFinding(
                    code="tandem_transfer_low_timing_margin",
                    severity="FAIL",
                    metric=f"transfer:{link_id}:margin_s",
                    observed_value=round(margin_s, 3),
                    limit_reference=f">= {active_profile.transfer_margin_min_s.min_value} s ({active_profile.transfer_margin_min_s.validation_status})",
                    message=f"Transfer {link_id} timing margin {margin_s:.3f} s is below {active_profile.transfer_margin_min_s.min_value:.2f} s limit.",
                )
            )

        if active_profile.transfer_position_error_max_mm.max_value is not None and pos_err_mm > active_profile.transfer_position_error_max_mm.max_value:
            tr_status = _merge_status(tr_status, "FAIL")
            tr_codes.append("tandem_transfer_position_error")
            findings.append(
                EngineeringFinding(
                    code="tandem_transfer_position_error",
                    severity="FAIL",
                    metric=f"transfer:{link_id}:radial_position_error_mm",
                    observed_value=round(pos_err_mm, 3),
                    limit_reference=f"<= {active_profile.transfer_position_error_max_mm.max_value} mm ({active_profile.transfer_position_error_max_mm.validation_status})",
                    message=f"Transfer {link_id} radial positioning error {pos_err_mm:.3f} mm exceeds {active_profile.transfer_position_error_max_mm.max_value:.2f} mm tolerance.",
                )
            )

        if active_profile.transfer_orientation_error_max_deg.max_value is not None and orient_deg > active_profile.transfer_orientation_error_max_deg.max_value:
            tr_status = _merge_status(tr_status, "FAIL")
            tr_codes.append("tandem_transfer_orientation_error")
            findings.append(
                EngineeringFinding(
                    code="tandem_transfer_orientation_error",
                    severity="FAIL",
                    metric=f"transfer:{link_id}:orientation_error_deg",
                    observed_value=round(orient_deg, 3),
                    limit_reference=f"<= {active_profile.transfer_orientation_error_max_deg.max_value} deg ({active_profile.transfer_orientation_error_max_deg.validation_status})",
                    message=f"Transfer {link_id} orientation error {orient_deg:.3f} deg exceeds {active_profile.transfer_orientation_error_max_deg.max_value:.2f} deg tolerance.",
                )
            )

        transfer_reports.append(
            {
                "from_station_id": tr.from_station_id,
                "to_station_id": tr.to_station_id,
                "status": tr_status,
                "finding_codes": tr_codes,
                "transfer_time_s": round(float(tr.transfer_time_s), 3),
                "available_window_s": round(float(tr.available_window_s), 3),
                "timing_margin_s": round(margin_s, 3),
                "radial_position_error_mm": round(pos_err_mm, 3),
                "orientation_error_deg": round(orient_deg, 3),
                "buffer_wip_count": tr.buffer_wip_count,
                "buffer_capacity": tr.buffer_capacity,
                "buffer_utilization_pct": round(buf_util_pct, 2),
                "buffer_utilization_status": "informational_no_limit_configured",
            }
        )

    # 4. Draw cushion, forming quality & dimensional capability (process-based draw station identification)
    nominal_binder_pressure_mpa = (float(inp.cushion_force_kn) * N_PER_KN) / float(inp.binder_contact_area_mm2)
    draw_stations = [st for st in inp.stations if st.operation_type == "draw"]
    all_draw_station_ids = [st.station_id for st in draw_stations]
    primary_draw_station_id: Optional[str] = None
    cushion_to_draw_ratio_pct: Optional[float] = None
    cushion_to_draw_ratios_by_station: Dict[str, Optional[float]] = {}

    if not draw_stations:
        not_applicable.append("cushion:ratio_to_draw")
    else:
        for dst in draw_stations:
            d_peak = float(dst.measured_peak_load_kn)
            cushion_to_draw_ratios_by_station[dst.station_id] = (
                round((float(inp.cushion_force_kn) / d_peak) * 100.0, 2) if d_peak > 0.0 else None
            )
        # Primary draw station is deterministically the first operation_type == "draw" station in sequence
        primary_draw = draw_stations[0]
        primary_draw_station_id = primary_draw.station_id
        primary_ratio = cushion_to_draw_ratios_by_station[primary_draw_station_id]
        if primary_ratio is not None:
            cushion_to_draw_ratio_pct = primary_ratio
            assessed.append("cushion:ratio_to_draw")
        else:
            not_applicable.append("cushion:ratio_to_draw")

    cushion_zone_imb_pct: Optional[float] = None
    cushion_zone_utils_pct: Optional[List[float]] = None
    if inp.cushion_zone_forces_kn is not None:
        z_forces = [float(z) for z in inp.cushion_zone_forces_kn]
        zero_zones = [idx for idx, z in enumerate(z_forces) if z == 0.0]
        z_avg = sum(z_forces) / len(z_forces)
        if z_avg == 0.0:
            # All cushion zones report 0.0 kN: relative imbalance is undefined (prevent division by zero)
            cushion_zone_imb_pct = None
            not_applicable.append("cushion:zone_imbalance")
            if float(inp.cushion_force_kn) > 0.0:
                findings.append(
                    EngineeringFinding(
                        code="tandem_cushion_all_zones_zero",
                        severity="FAIL",
                        metric="cushion_zone_forces_kn",
                        observed_value=z_forces,
                        limit_reference="Non-zero zone forces expected when cushion_force_kn > 0",
                        message=(
                            f"All {len(z_forces)} cushion zones report 0.0 kN while total cushion_force_kn is "
                            f"{float(inp.cushion_force_kn):.1f} kN; check cushion pressure supply or zone load sensors."
                        ),
                    )
                )
            else:
                findings.append(
                    EngineeringFinding(
                        code="tandem_cushion_all_zones_zero",
                        severity="WARN",
                        metric="cushion_zone_forces_kn",
                        observed_value=z_forces,
                        limit_reference="Cushion zone balance undefined when all zones read 0.0 kN",
                        message=(
                            f"All {len(z_forces)} cushion zones report 0.0 kN (cushion_force_kn = 0.0 kN); "
                            "relative zone imbalance is undefined; verify cushion engagement and sensor state."
                        ),
                    )
                )
        else:
            cushion_zone_imb_pct = (max(abs(z - z_avg) for z in z_forces) / z_avg) * 100.0
            assessed.append("cushion:zone_imbalance")
            if zero_zones:
                findings.append(
                    EngineeringFinding(
                        code="tandem_cushion_zone_zero_force",
                        severity="FAIL",
                        metric="cushion_zone_forces_kn",
                        observed_value=zero_zones,
                        limit_reference="All active cushion zones > 0.0 kN",
                        message=(
                            f"Zero force (0.0 kN) detected on cushion zone index(es) {zero_zones}; "
                            "inspect for failed cushion cylinder, pressure loss, or sensor fault."
                        ),
                    )
                )
            if active_profile.cushion_zone_imbalance_max_pct.max_value is not None and cushion_zone_imb_pct > active_profile.cushion_zone_imbalance_max_pct.max_value:
                findings.append(
                    EngineeringFinding(
                        code="tandem_cushion_zone_imbalance",
                        severity="FAIL",
                        metric="cushion_zone_imbalance_pct",
                        observed_value=round(cushion_zone_imb_pct, 2),
                        limit_reference=f"<= {active_profile.cushion_zone_imbalance_max_pct.max_value}% ({active_profile.cushion_zone_imbalance_max_pct.validation_status})",
                        message=f"Multi-zone cushion imbalance {cushion_zone_imb_pct:.2f}% exceeds {active_profile.cushion_zone_imbalance_max_pct.max_value:.1f}% limit; rebalance cushion cylinders.",
                    )
                )
    else:
        not_assessed.append("cushion:zone_imbalance")

    if inp.cushion_zone_rated_kn is not None and inp.cushion_zone_forces_kn is not None:
        cushion_zone_utils_pct = [
            round((float(zf) / float(zr)) * 100.0, 2)
            for zf, zr in zip(inp.cushion_zone_forces_kn, inp.cushion_zone_rated_kn)
        ]
        assessed.append("cushion:zone_utilization")
        max_zu = max(cushion_zone_utils_pct)
        if active_profile.cushion_zone_utilization_max_pct.max_value is not None and max_zu > active_profile.cushion_zone_utilization_max_pct.max_value:
            findings.append(
                EngineeringFinding(
                    code="tandem_cushion_zone_overload",
                    severity="FAIL",
                    metric="cushion_zone_utilization_pct",
                    observed_value=max_zu,
                    limit_reference=f"<= {active_profile.cushion_zone_utilization_max_pct.max_value}% ({active_profile.cushion_zone_utilization_max_pct.validation_status})",
                    message=f"Peak cushion zone utilization {max_zu:.2f}% exceeds {active_profile.cushion_zone_utilization_max_pct.max_value:.1f}% limit.",
                )
            )
    else:
        not_assessed.append("cushion:zone_utilization")

    if inp.binder_blueing_pct is not None:
        assessed.append("forming:binder_blueing")
        if active_profile.binder_blueing_min_pct.min_value is not None and float(inp.binder_blueing_pct) < active_profile.binder_blueing_min_pct.min_value:
            findings.append(
                EngineeringFinding(
                    code="tandem_low_binder_blueing",
                    severity="WARN",
                    metric="binder_blueing_pct",
                    observed_value=round(float(inp.binder_blueing_pct), 2),
                    limit_reference=f">= {active_profile.binder_blueing_min_pct.min_value}% ({active_profile.binder_blueing_min_pct.validation_status})",
                    message=f"Binder blueing contact {float(inp.binder_blueing_pct):.1f}% < {active_profile.binder_blueing_min_pct.min_value:.1f}%; return die to spotting press.",
                )
            )
    else:
        not_assessed.append("forming:binder_blueing")

    # Thinning & FLD margin (required measurements)
    thin_spec = active_profile.thinning_max_pct_by_material[inp.material_family]
    assessed.append("forming:thinning_pct")
    if thin_spec.max_value is not None and float(inp.measured_thinning_pct) > thin_spec.max_value:
        findings.append(
            EngineeringFinding(
                code="tandem_excessive_thinning",
                severity="FAIL",
                metric="measured_thinning_pct",
                observed_value=round(float(inp.measured_thinning_pct), 2),
                limit_reference=f"<= {thin_spec.max_value}% for {inp.material_family} ({thin_spec.validation_status})",
                message=f"Measured thinning {float(inp.measured_thinning_pct):.2f}% exceeds {thin_spec.max_value:.1f}% illustrative limit for {inp.material_family}; review binder force and draw-bead restraint.",
            )
        )

    assessed.append("forming:fld_safety_margin")
    if active_profile.fld_margin_min_pct.min_value is not None and float(inp.fld_safety_margin_pct) < active_profile.fld_margin_min_pct.min_value:
        findings.append(
            EngineeringFinding(
                code="tandem_low_fld_margin",
                severity="FAIL",
                metric="fld_safety_margin_pct",
                observed_value=round(float(inp.fld_safety_margin_pct), 2),
                limit_reference=f">= {active_profile.fld_margin_min_pct.min_value}% ({active_profile.fld_margin_min_pct.validation_status})",
                message=f"FLD safety margin {float(inp.fld_safety_margin_pct):.2f}% < {active_profile.fld_margin_min_pct.min_value:.1f}%; elevated splitting risk.",
            )
        )

    if inp.draw_in_asymmetry_mm is not None:
        assessed.append("forming:draw_in_asymmetry")
        if active_profile.draw_in_asymmetry_max_mm.max_value is not None and float(inp.draw_in_asymmetry_mm) > active_profile.draw_in_asymmetry_max_mm.max_value:
            findings.append(
                EngineeringFinding(
                    code="tandem_draw_in_asymmetry",
                    severity="FAIL",
                    metric="draw_in_asymmetry_mm",
                    observed_value=round(float(inp.draw_in_asymmetry_mm), 2),
                    limit_reference=f"<= {active_profile.draw_in_asymmetry_max_mm.max_value} mm ({active_profile.draw_in_asymmetry_max_mm.validation_status})",
                    message=f"Binder draw-in asymmetry {float(inp.draw_in_asymmetry_mm):.2f} mm exceeds {active_profile.draw_in_asymmetry_max_mm.max_value:.1f} mm limit.",
                )
            )
    else:
        not_assessed.append("forming:draw_in_asymmetry")

    assessed.append("quality:class_a_cosmetic")
    if inp.class_a_cosmetic_defect is not None and inp.class_a_cosmetic_defect.strip():
        findings.append(
            EngineeringFinding(
                code="tandem_class_a_cosmetic_defect",
                severity="FAIL",
                metric="class_a_cosmetic_defect",
                observed_value=inp.class_a_cosmetic_defect.strip(),
                limit_reference="None",
                message=f"Class-A cosmetic defect detected ({inp.class_a_cosmetic_defect.strip()}); stone panel, inspect blank cleanliness and multi-zone cushion.",
            )
        )

    # Dimensional & springback (three separate criteria; never infer Cpk from flange deviation)
    if inp.measured_springback_deg is not None:
        assessed.append("dimensional:springback_deg")
        if active_profile.springback_max_deg.max_value is not None and float(inp.measured_springback_deg) > active_profile.springback_max_deg.max_value:
            findings.append(
                EngineeringFinding(
                    code="tandem_excessive_springback",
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
                    code="tandem_flange_deviation",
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
                    code="tandem_low_dimensional_cpk",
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
                    code="tandem_marginal_dimensional_cpk",
                    severity="WARN",
                    metric="dimensional_cpk",
                    observed_value=round(cpk, 3),
                    limit_reference=f">= {active_profile.cpk_pass_min} PASS ({active_profile.cpk_spec.validation_status})",
                    message=f"Dimensional Cpk {cpk:.3f} is marginal (< {active_profile.cpk_pass_min:.2f}); monitor process stability.",
                )
            )
    else:
        not_assessed.append("dimensional:cpk")

    # 5. Production analytics: bottleneck, balance, theoretical capacity vs. measured gross/good output & OEE
    cycle_times = [float(st.cycle_time_s) for st in inp.stations]
    t_bn = max(cycle_times)
    bn_station = inp.stations[cycle_times.index(t_bn)].station_id
    n_stations = len(inp.stations)
    line_balance_pct = (sum(cycle_times) / (n_stations * t_bn)) * 100.0

    spm_ideal = 60.0 / t_bn
    jph_ideal = spm_ideal * 60.0
    target_jph = (float(inp.target_spm) * 60.0) if inp.target_spm is not None else None
    avail = float(inp.availability_ratio)
    qual = float(inp.quality_ratio)
    # Theoretical good output per planned hour assuming 100% ideal speed (explicitly NOT measured output)
    theoretical_good_jph_at_ideal_speed = jph_ideal * avail * qual

    assessed.append("production:line_balance_efficiency")
    if active_profile.line_balance_warn_below_pct.warn_below is not None and line_balance_pct < active_profile.line_balance_warn_below_pct.warn_below:
        findings.append(
            EngineeringFinding(
                code="tandem_low_line_balance",
                severity="WARN",
                metric="line_balance_efficiency_pct",
                observed_value=round(line_balance_pct, 2),
                limit_reference=f">= {active_profile.line_balance_warn_below_pct.warn_below}% ({active_profile.line_balance_warn_below_pct.validation_status})",
                message=f"Line balance efficiency {line_balance_pct:.2f}% (bottleneck: {bn_station} at {t_bn:.2f} s) is below {active_profile.line_balance_warn_below_pct.warn_below:.1f}% advisory target.",
            )
        )

    performance_ratio: Optional[float] = None
    oee_pct: Optional[float] = None
    actual_gross_jph_planned: Optional[float] = None
    actual_good_jph_planned: Optional[float] = None
    production_measurement_status: str

    if inp.actual_gross_jph_running is not None:
        actual_running = float(inp.actual_gross_jph_running)
        raw_perf = actual_running / jph_ideal
        if raw_perf > 1.0:
            performance_ratio = 1.0
            findings.append(
                EngineeringFinding(
                    code="tandem_actual_rate_exceeds_ideal_capacity",
                    severity="WARN",
                    metric="actual_gross_jph_running",
                    observed_value={"actual_gross_jph_running": round(actual_running, 1), "ideal_jph": round(jph_ideal, 1)},
                    limit_reference=f"<= {jph_ideal:.1f} JPH (bottleneck ideal capacity)",
                    message=(
                        f"Measured gross running rate ({actual_running:.1f} JPH) exceeds ideal bottleneck capacity "
                        f"({jph_ideal:.1f} JPH); performance capped at 100%. Verify bottleneck cycle_time_s and stroke counter."
                    ),
                )
            )
        else:
            performance_ratio = raw_perf

        actual_gross_jph_planned = actual_running * avail
        actual_good_jph_planned = actual_gross_jph_planned * qual
        oee_pct = avail * performance_ratio * qual * 100.0
        production_measurement_status = "measured_complete"

        assessed.extend(["production:performance_ratio", "production:oee"])
        if active_profile.oee_warn_below_pct.warn_below is not None and oee_pct < active_profile.oee_warn_below_pct.warn_below:
            findings.append(
                EngineeringFinding(
                    code="tandem_low_oee",
                    severity="WARN",
                    metric="oee_pct",
                    observed_value=round(oee_pct, 2),
                    limit_reference=f">= {active_profile.oee_warn_below_pct.warn_below}% ({active_profile.oee_warn_below_pct.validation_status})",
                    message=f"Measured tandem OEE {oee_pct:.2f}% (A={avail:.3f}, P={performance_ratio:.3f}, Q={qual:.3f}) is below {active_profile.oee_warn_below_pct.warn_below:.1f}% advisory target.",
                )
            )
    else:
        production_measurement_status = "incomplete_missing_actual_gross_jph_running"
        not_assessed.extend(["production:performance_ratio", "production:oee"])

    # 6. High-strength material informational advisory (never downgrades PASS)
    if float(inp.ultimate_tensile_mpa) >= active_profile.high_strength_review_uts_mpa:
        findings.append(
            EngineeringFinding(
                code="high_strength_tandem_review",
                severity="INFO",
                metric="ultimate_tensile_mpa",
                observed_value=float(inp.ultimate_tensile_mpa),
                limit_reference=f">= {active_profile.high_strength_review_uts_mpa} MPa (advisory review)",
                message="High-strength sheet (>= 780 MPa UTS): advisory engineering review recommended for springback compensation, die wear, and cushion/tonnage margins.",
            )
        )

    # Conservative status merge across all findings (INFO never downgrades PASS)
    status = "PASS"
    for f in findings:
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
        "station_count": n_stations,
        "bottleneck_station_id": bn_station,
        "bottleneck_cycle_time_s": round(t_bn, 3),
        "line_balance_efficiency_pct": round(line_balance_pct, 2),
        "ideal_spm": round(spm_ideal, 2),
        "ideal_jph": round(jph_ideal, 1),
        "target_jph": round(target_jph, 1) if target_jph is not None else None,
        "theoretical_good_jph_at_ideal_speed": round(theoretical_good_jph_at_ideal_speed, 1),
        "actual_gross_jph_running": round(float(inp.actual_gross_jph_running), 1) if inp.actual_gross_jph_running is not None else None,
        "actual_gross_jph_planned": round(actual_gross_jph_planned, 1) if actual_gross_jph_planned is not None else None,
        "actual_good_jph_planned": round(actual_good_jph_planned, 1) if actual_good_jph_planned is not None else None,
        "availability_ratio": round(avail, 4),
        "performance_ratio": round(performance_ratio, 4) if performance_ratio is not None else None,
        "quality_ratio": round(qual, 4),
        "oee_pct": round(oee_pct, 2) if oee_pct is not None else None,
        "production_measurement_status": production_measurement_status,
        "max_station_load_utilization_pct": round(max_load_util, 2),
        "max_station_energy_utilization_pct": round(max_energy_util, 2) if max_energy_util is not None else None,
        "max_corner_imbalance_pct": round(max_corner_imb, 2) if max_corner_imb is not None else None,
        "min_transfer_margin_s": round(min_xfer_margin, 3) if min_xfer_margin is not None else None,
        "max_transfer_position_error_mm": round(max_pos_err, 3),
        "max_transfer_orientation_error_deg": round(max_orient_err, 3),
        "nominal_binder_pressure_mpa": round(nominal_binder_pressure_mpa, 3),
        "primary_draw_station_id": primary_draw_station_id,
        "all_draw_station_ids": all_draw_station_ids,
        "cushion_to_draw_force_ratio_pct": cushion_to_draw_ratio_pct,
        "cushion_to_draw_ratios_by_station": cushion_to_draw_ratios_by_station,
        "cushion_zone_imbalance_pct": round(cushion_zone_imb_pct, 2) if cushion_zone_imb_pct is not None else None,
        "cushion_zone_utilization_pct": cushion_zone_utils_pct,
        "binder_blueing_pct": round(float(inp.binder_blueing_pct), 2) if inp.binder_blueing_pct is not None else None,
        "measured_thinning_pct": round(float(inp.measured_thinning_pct), 2),
        "fld_safety_margin_pct": round(float(inp.fld_safety_margin_pct), 2),
        "draw_in_asymmetry_mm": round(float(inp.draw_in_asymmetry_mm), 2) if inp.draw_in_asymmetry_mm is not None else None,
        "measured_springback_deg": round(float(inp.measured_springback_deg), 2) if inp.measured_springback_deg is not None else None,
        "flange_deviation_mm": round(float(inp.flange_deviation_mm), 3) if inp.flange_deviation_mm is not None else None,
        "dimensional_cpk": round(float(inp.dimensional_cpk), 3) if inp.dimensional_cpk is not None else None,
        "stations": station_reports,
        "transfers": transfer_reports,
        "assessment_coverage": assessment_coverage,
    }

    provenance = CalculationProvenance(
        module_version=TANDEM_MODULE_VERSION,
        threshold_profile_version=active_profile.profile_version,
        boundary_convention="inclusive_pass_on_limits_strict_warn_below_economic_critical_block_above_100pct_load_or_negative_transfer_margin",
        advisory_only=True,
        details={
            "process_classification": "tandem_stamping",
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
            "draw_station_selection_rule": "first_station_with_operation_type_eq_draw_in_sequence",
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

    return TandemResult(status=status, metrics=metrics, findings=findings, provenance=provenance)
