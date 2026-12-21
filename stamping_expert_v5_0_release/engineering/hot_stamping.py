"""Authoritative, deterministic, advisory-only Hot Stamping (PHS) & 3D Laser Engineering Module.

Stage 3D — Press-Hardened Steel (22MnB5 / AlSi-coated & bare boron steel) Hot Stamping
and Post-Processing 5-Axis 3D Fiber-Laser Trimming physics evaluator.

Engineering principles:
  * Every calculation is deterministic, traceable, and unit-explicit.
  * Every threshold carries explicit provenance and validation_status ("illustrative_default").
  * Missing optional measurements remain None and are tracked in `assessment_coverage`
    (never fabricated or defaulted to pass).
  * Safety-critical & metallurgical crash-structure failures (`CRITICAL_BLOCK`) always
    take precedence over `FAIL`, `WARN`, `INFO`, and `PASS`.
  * Outputs are strictly advisory (`advisory_only=True`) with zero PLC, furnace, robot,
    press, or laser machine-control authority.
"""

from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

from core.schemas import (
    CalculationProvenance,
    EngineeringFinding,
    ThresholdSpec,
    require_bool,
    require_finite_number,
)

HOT_STAMPING_MODULE_VERSION = "hot_stamping_v5.0.0"
HOT_STAMPING_PROFILE_VERSION = "hot_stamping_default_v5.0.0"

KN_PER_METRIC_TF = 9.80665
KN_PER_US_STF = 8.896443230521

VALID_PHS_GRADES = (
    "22mnb5_alsi",
    "22mnb5_uncoated",
    "22mnb5_zn",
    "usibor_2000",
)

CANONICAL_INPUT_UNITS: Dict[str, str] = {
    "sheet_thickness_mm": "mm",
    "furnace_temp_c": "degC",
    "furnace_soak_time_s": "s",
    "furnace_dew_point_c": "degC",
    "transfer_time_s": "s",
    "blank_entry_temp_c": "degC",
    "quench_rate_c_per_s": "degC/s",
    "part_extraction_temp_c": "degC",
    "chiller_delta_t_c": "degC",
    "press_rated_capacity_kn": "kN",
    "measured_press_load_kn": "kN",
    "measured_hardness_hrc": "HRC",
    "laser_haz_microcrack_um": "um",
    "laser_assist_gas_bar": "bar",
    "ideal_spm": "strokes/min",
    "availability_ratio": "ratio (0..1)",
    "quality_ratio": "ratio (0..1)",
    "actual_gross_jph_running": "JPH (parts/running-hour)",
}

CALCULATION_BOUNDARIES: Dict[str, str] = {
    "metallurgical_basis": "22MnB5 CCT martensite transformation requires full austenitization (900-950 C), rapid robotic transfer (<= 7.0 s) above Ar3, and water-cooled die quench (>= 27.0 C/s).",
    "laser_trim_basis": "5-axis 3D fiber-laser trimming HAZ micro-crack depth and N2 assist-gas shielding to prevent hydrogen/oxidation edge cracking on ultra-high-strength (> 1,500 MPa) martensitic parts.",
    "advisory_scope": "Deterministic process evaluation only; no PLC, furnace, robot, press, or laser actuation authority.",
}

_STATUS_SEVERITY: Dict[str, int] = {
    "PASS": 0,
    "WARN": 1,
    "FAIL": 2,
    "CRITICAL_BLOCK": 3,
}


def _merge_status(current: str, incoming: str) -> str:
    return incoming if _STATUS_SEVERITY.get(incoming, 0) > _STATUS_SEVERITY.get(current, 0) else current


@dataclass(frozen=True)
class HotStampingThresholdProfile:
    """Versioned, provenance-tracked threshold profile for PHS hot stamping & 3D laser."""

    profile_version: str
    furnace_temp_window_c: ThresholdSpec
    furnace_soak_time_min_s: ThresholdSpec
    furnace_dew_point_window_c: ThresholdSpec
    transfer_time_critical_max_s: ThresholdSpec
    blank_entry_temp_min_c: ThresholdSpec
    quench_rate_critical_min_c_per_s: ThresholdSpec
    part_extraction_temp_max_c: ThresholdSpec
    chiller_delta_t_max_c: ThresholdSpec
    press_load_max_pct: ThresholdSpec
    press_overload_critical_pct: float
    hardness_critical_min_hrc: ThresholdSpec
    laser_haz_microcrack_max_um: ThresholdSpec
    laser_assist_gas_min_bar: ThresholdSpec
    oee_warn_below_pct: ThresholdSpec


def default_hot_stamping_profile() -> HotStampingThresholdProfile:
    """Returns the illustrative default hot stamping & 3D laser threshold profile."""
    return HotStampingThresholdProfile(
        profile_version=HOT_STAMPING_PROFILE_VERSION,
        furnace_temp_window_c=ThresholdSpec(
            name="furnace_temp_window_c",
            unit="degC",
            min_value=900.0,
            max_value=950.0,
            validation_status="illustrative_default",
            source="22MnB5 AlSi austenitizing window (above Ac3 without AlSi coating over-diffusion)",
        ),
        furnace_soak_time_min_s=ThresholdSpec(
            name="furnace_soak_time_min_s",
            unit="s",
            min_value=180.0,
            validation_status="illustrative_default",
            source="Illustrative minimum austenitizing soak time for 1.0-2.0 mm 22MnB5 blanks",
        ),
        furnace_dew_point_window_c=ThresholdSpec(
            name="furnace_dew_point_window_c",
            unit="degC",
            min_value=-10.0,
            max_value=5.0,
            validation_status="illustrative_default",
            source="Illustrative furnace atmosphere dew-point window to control hydrogen uptake",
        ),
        transfer_time_critical_max_s=ThresholdSpec(
            name="transfer_time_critical_max_s",
            unit="s",
            max_value=7.0,
            validation_status="illustrative_default",
            source="Critical furnace-to-press transfer ceiling before ferrite/bainite onset",
        ),
        blank_entry_temp_min_c=ThresholdSpec(
            name="blank_entry_temp_min_c",
            unit="degC",
            min_value=780.0,
            validation_status="illustrative_default",
            source="Minimum blank die-closure entry temperature above Ar3",
        ),
        quench_rate_critical_min_c_per_s=ThresholdSpec(
            name="quench_rate_critical_min_c_per_s",
            unit="degC/s",
            min_value=27.0,
            validation_status="illustrative_default",
            source="Critical 22MnB5 CCT martensitic cooling rate threshold",
        ),
        part_extraction_temp_max_c=ThresholdSpec(
            name="part_extraction_temp_max_c",
            unit="degC",
            max_value=200.0,
            validation_status="illustrative_default",
            source="Maximum die-extraction temperature below Mf to prevent thermal distortion",
        ),
        chiller_delta_t_max_c=ThresholdSpec(
            name="chiller_delta_t_max_c",
            unit="degC",
            max_value=8.0,
            validation_status="illustrative_default",
            source="Illustrative die-cooling water supply/return delta-T ceiling",
        ),
        press_load_max_pct=ThresholdSpec(
            name="press_load_max_pct",
            unit="%",
            max_value=85.0,
            validation_status="illustrative_default",
            source="Continuous hydraulic/servo PHS press operating load limit",
        ),
        press_overload_critical_pct=100.0,
        hardness_critical_min_hrc=ThresholdSpec(
            name="hardness_critical_min_hrc",
            unit="HRC",
            min_value=46.0,
            validation_status="illustrative_default",
            source="Minimum quenched martensitic hardness for crash-relevant 22MnB5 structure",
        ),
        laser_haz_microcrack_max_um=ThresholdSpec(
            name="laser_haz_microcrack_max_um",
            unit="um",
            max_value=50.0,
            validation_status="illustrative_default",
            source="5-axis 3D fiber-laser trimmed edge HAZ micro-crack depth limit",
        ),
        laser_assist_gas_min_bar=ThresholdSpec(
            name="laser_assist_gas_min_bar",
            unit="bar",
            min_value=12.0,
            validation_status="illustrative_default",
            source="Minimum N2 assist-gas pressure for oxide-free PHS laser cutting",
        ),
        oee_warn_below_pct=ThresholdSpec(
            name="oee_warn_below_pct",
            unit="%",
            warn_below=75.0,
            validation_status="illustrative_default",
            source="Advisory hot-stamping line OEE target",
        ),
    )


def _require_spec(spec: Any, name: str) -> ThresholdSpec:
    if not isinstance(spec, ThresholdSpec):
        raise TypeError(f"profile.{name} must be a ThresholdSpec; got {type(spec).__name__}.")
    return spec


def _validate_hot_stamping_profile(profile: HotStampingThresholdProfile) -> None:
    if not isinstance(profile, HotStampingThresholdProfile):
        raise TypeError(f"profile must be a HotStampingThresholdProfile; got {type(profile).__name__}.")
    if not isinstance(profile.profile_version, str) or not profile.profile_version.strip():
        raise ValueError("profile.profile_version must be a non-empty string.")

    f_win = _require_spec(profile.furnace_temp_window_c, "furnace_temp_window_c")
    f_min = require_finite_number(f_win.min_value, "profile.furnace_temp_window_c.min_value", min_value=700.0, max_value=1100.0)
    require_finite_number(f_win.max_value, "profile.furnace_temp_window_c.max_value", min_value=f_min, min_inclusive=False, max_value=1150.0)

    soak = _require_spec(profile.furnace_soak_time_min_s, "furnace_soak_time_min_s")
    require_finite_number(soak.min_value, "profile.furnace_soak_time_min_s.min_value", min_value=0.0, min_inclusive=False)

    dew = _require_spec(profile.furnace_dew_point_window_c, "furnace_dew_point_window_c")
    d_min = require_finite_number(dew.min_value, "profile.furnace_dew_point_window_c.min_value", min_value=-60.0, max_value=40.0)
    require_finite_number(dew.max_value, "profile.furnace_dew_point_window_c.max_value", min_value=d_min, min_inclusive=False, max_value=50.0)

    # Non-weakening critical transfer ceiling (<= 7.0 s physical martensite limit)
    xfer = _require_spec(profile.transfer_time_critical_max_s, "transfer_time_critical_max_s")
    require_finite_number(xfer.max_value, "profile.transfer_time_critical_max_s.max_value", min_value=0.0, min_inclusive=False, max_value=7.0)

    entry = _require_spec(profile.blank_entry_temp_min_c, "blank_entry_temp_min_c")
    require_finite_number(entry.min_value, "profile.blank_entry_temp_min_c.min_value", min_value=600.0, max_value=1050.0)

    # Non-weakening critical quench floor (>= 27.0 C/s CCT martensite threshold)
    quench = _require_spec(profile.quench_rate_critical_min_c_per_s, "quench_rate_critical_min_c_per_s")
    require_finite_number(quench.min_value, "profile.quench_rate_critical_min_c_per_s.min_value", min_value=27.0)

    ext = _require_spec(profile.part_extraction_temp_max_c, "part_extraction_temp_max_c")
    require_finite_number(ext.max_value, "profile.part_extraction_temp_max_c.max_value", min_value=20.0, max_value=450.0)

    chiller = _require_spec(profile.chiller_delta_t_max_c, "chiller_delta_t_max_c")
    require_finite_number(chiller.max_value, "profile.chiller_delta_t_max_c.max_value", min_value=0.0, min_inclusive=False)

    p_crit = require_finite_number(
        profile.press_overload_critical_pct,
        "profile.press_overload_critical_pct",
        min_value=0.0,
        min_inclusive=False,
        max_value=100.0,
    )
    p_load = _require_spec(profile.press_load_max_pct, "press_load_max_pct")
    require_finite_number(
        p_load.max_value,
        "profile.press_load_max_pct.max_value",
        min_value=0.0,
        min_inclusive=False,
        max_value=p_crit,
    )

    hrc = _require_spec(profile.hardness_critical_min_hrc, "hardness_critical_min_hrc")
    require_finite_number(hrc.min_value, "profile.hardness_critical_min_hrc.min_value", min_value=30.0, max_value=65.0)

    haz = _require_spec(profile.laser_haz_microcrack_max_um, "laser_haz_microcrack_max_um")
    require_finite_number(haz.max_value, "profile.laser_haz_microcrack_max_um.max_value", min_value=0.0, min_inclusive=False)

    gas = _require_spec(profile.laser_assist_gas_min_bar, "laser_assist_gas_min_bar")
    require_finite_number(gas.min_value, "profile.laser_assist_gas_min_bar.min_value", min_value=0.0, min_inclusive=False)

    oee = _require_spec(profile.oee_warn_below_pct, "oee_warn_below_pct")
    require_finite_number(oee.warn_below, "profile.oee_warn_below_pct.warn_below", min_value=0.0, max_value=100.0)


@dataclass(frozen=True)
class HotStampingInput:
    """Validated process-level input contract for PHS hot stamping & 3D laser trimming."""

    material_grade: str
    sheet_thickness_mm: float
    furnace_temp_c: float
    transfer_time_s: float
    quench_rate_c_per_s: float
    laser_haz_microcrack_um: float
    ideal_spm: float
    availability_ratio: float
    quality_ratio: float
    safety_plc_interlock_fault: bool = False
    chiller_flow_fault: bool = False
    laser_enclosure_interlock_fault: bool = False
    furnace_soak_time_s: Optional[float] = None
    furnace_dew_point_c: Optional[float] = None
    blank_entry_temp_c: Optional[float] = None
    part_extraction_temp_c: Optional[float] = None
    chiller_delta_t_c: Optional[float] = None
    press_rated_capacity_kn: Optional[float] = None
    measured_press_load_kn: Optional[float] = None
    measured_hardness_hrc: Optional[float] = None
    laser_assist_gas_bar: Optional[float] = None
    actual_gross_jph_running: Optional[float] = None


@dataclass(frozen=True)
class HotStampingResult:
    """Structured advisory output with metallurgical/laser metrics, findings, and provenance."""

    status: str  # "PASS", "WARN", "FAIL", "CRITICAL_BLOCK"
    metrics: Dict[str, Any]
    findings: List[EngineeringFinding]
    provenance: CalculationProvenance


def _validate_inputs(inp: HotStampingInput) -> None:
    if not isinstance(inp, HotStampingInput):
        raise TypeError(f"inp must be a HotStampingInput; got {type(inp).__name__}.")
    if not isinstance(inp.material_grade, str) or inp.material_grade not in VALID_PHS_GRADES:
        raise ValueError(f"material_grade must be one of {VALID_PHS_GRADES}; got {inp.material_grade!r}.")

    require_finite_number(inp.sheet_thickness_mm, "sheet_thickness_mm", min_value=0.4, max_value=6.0)
    require_finite_number(inp.furnace_temp_c, "furnace_temp_c", min_value=20.0, max_value=1400.0)
    require_finite_number(inp.transfer_time_s, "transfer_time_s", min_value=0.0, min_inclusive=False)
    require_finite_number(inp.quench_rate_c_per_s, "quench_rate_c_per_s", min_value=0.0)
    require_finite_number(inp.laser_haz_microcrack_um, "laser_haz_microcrack_um", min_value=0.0)
    require_finite_number(inp.ideal_spm, "ideal_spm", min_value=0.0, min_inclusive=False)
    require_finite_number(inp.availability_ratio, "availability_ratio", min_value=0.0, max_value=1.0)
    require_finite_number(inp.quality_ratio, "quality_ratio", min_value=0.0, max_value=1.0)

    require_bool(inp.safety_plc_interlock_fault, "safety_plc_interlock_fault")
    require_bool(inp.chiller_flow_fault, "chiller_flow_fault")
    require_bool(inp.laser_enclosure_interlock_fault, "laser_enclosure_interlock_fault")

    if inp.furnace_soak_time_s is not None:
        require_finite_number(inp.furnace_soak_time_s, "furnace_soak_time_s", min_value=0.0, min_inclusive=False)
    if inp.furnace_dew_point_c is not None:
        require_finite_number(inp.furnace_dew_point_c, "furnace_dew_point_c", min_value=-80.0, max_value=80.0)
    if inp.blank_entry_temp_c is not None:
        require_finite_number(inp.blank_entry_temp_c, "blank_entry_temp_c", min_value=20.0, max_value=1400.0)
    if inp.part_extraction_temp_c is not None:
        require_finite_number(inp.part_extraction_temp_c, "part_extraction_temp_c", min_value=20.0, max_value=1000.0)
    if inp.chiller_delta_t_c is not None:
        require_finite_number(inp.chiller_delta_t_c, "chiller_delta_t_c", min_value=0.0)

    if (inp.press_rated_capacity_kn is None) != (inp.measured_press_load_kn is None):
        raise ValueError("press_rated_capacity_kn and measured_press_load_kn must both be provided or both be None.")
    if inp.press_rated_capacity_kn is not None:
        require_finite_number(inp.press_rated_capacity_kn, "press_rated_capacity_kn", min_value=0.0, min_inclusive=False)
        require_finite_number(inp.measured_press_load_kn, "measured_press_load_kn", min_value=0.0)

    if inp.measured_hardness_hrc is not None:
        require_finite_number(inp.measured_hardness_hrc, "measured_hardness_hrc", min_value=10.0, max_value=70.0)
    if inp.laser_assist_gas_bar is not None:
        require_finite_number(inp.laser_assist_gas_bar, "laser_assist_gas_bar", min_value=0.0)
    if inp.actual_gross_jph_running is not None:
        require_finite_number(inp.actual_gross_jph_running, "actual_gross_jph_running", min_value=0.0)


def evaluate_hot_stamping(
    inp: HotStampingInput,
    profile: Optional[HotStampingThresholdProfile] = None,
) -> HotStampingResult:
    """Deterministically evaluates PHS hot stamping metallurgy, quenching, 3D laser, and OEE."""
    active_profile = default_hot_stamping_profile() if profile is None else profile
    _validate_hot_stamping_profile(active_profile)
    _validate_inputs(inp)

    findings: List[EngineeringFinding] = []
    assessed: List[str] = []
    not_assessed: List[str] = []

    # 1. Safety interlocks (CRITICAL_BLOCK precedence)
    assessed.append("safety:plc_interlock")
    if inp.safety_plc_interlock_fault:
        findings.append(
            EngineeringFinding(
                code="hot_stamp_safety_plc_interlock_fault",
                severity="CRITICAL_BLOCK",
                metric="safety_plc_interlock_fault",
                observed_value=True,
                limit_reference="False",
                message="Hot-stamping cell safety PLC interlock fault active; stop press and transfer robot.",
            )
        )

    assessed.append("safety:chiller_flow_interlock")
    if inp.chiller_flow_fault:
        findings.append(
            EngineeringFinding(
                code="hot_stamp_chiller_flow_fault",
                severity="CRITICAL_BLOCK",
                metric="chiller_flow_fault",
                observed_value=True,
                limit_reference="False",
                message="Die-cooling chiller flow fault active; quench integrity compromised.",
            )
        )

    assessed.append("safety:laser_enclosure_interlock")
    if inp.laser_enclosure_interlock_fault:
        findings.append(
            EngineeringFinding(
                code="hot_stamp_laser_enclosure_interlock_fault",
                severity="CRITICAL_BLOCK",
                metric="laser_enclosure_interlock_fault",
                observed_value=True,
                limit_reference="False",
                message="3D fiber-laser Class-1 enclosure interlock fault active; beam emission prohibited.",
            )
        )

    # 2. Austenitizing furnace checks
    f_temp = float(inp.furnace_temp_c)
    f_min = active_profile.furnace_temp_window_c.min_value
    f_max = active_profile.furnace_temp_window_c.max_value
    assessed.append("furnace:austenitizing_temp_c")
    if (f_min is not None and f_temp < f_min) or (f_max is not None and f_temp > f_max):
        findings.append(
            EngineeringFinding(
                code="hot_stamp_furnace_temp_out_of_window",
                severity="FAIL",
                metric="furnace_temp_c",
                observed_value=round(f_temp, 2),
                limit_reference=f"{f_min}-{f_max} degC ({active_profile.furnace_temp_window_c.validation_status})",
                message=f"Furnace temp {f_temp:.1f} C outside {f_min:.0f}-{f_max:.0f} C austenitizing window.",
            )
        )

    if inp.furnace_soak_time_s is not None:
        soak_s = float(inp.furnace_soak_time_s)
        assessed.append("furnace:soak_time_s")
        if active_profile.furnace_soak_time_min_s.min_value is not None and soak_s < active_profile.furnace_soak_time_min_s.min_value:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_insufficient_soak_time",
                    severity="FAIL",
                    metric="furnace_soak_time_s",
                    observed_value=round(soak_s, 1),
                    limit_reference=f">= {active_profile.furnace_soak_time_min_s.min_value} s ({active_profile.furnace_soak_time_min_s.validation_status})",
                    message=f"Furnace soak time {soak_s:.1f} s < {active_profile.furnace_soak_time_min_s.min_value:.1f} s; incomplete austenitization risk.",
                )
            )
    else:
        not_assessed.append("furnace:soak_time_s")

    if inp.furnace_dew_point_c is not None:
        dew_c = float(inp.furnace_dew_point_c)
        d_min = active_profile.furnace_dew_point_window_c.min_value
        d_max = active_profile.furnace_dew_point_window_c.max_value
        assessed.append("furnace:dew_point_c")
        if (d_min is not None and dew_c < d_min) or (d_max is not None and dew_c > d_max):
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_dew_point_out_of_window",
                    severity="WARN",
                    metric="furnace_dew_point_c",
                    observed_value=round(dew_c, 2),
                    limit_reference=f"{d_min} to {d_max} degC ({active_profile.furnace_dew_point_window_c.validation_status})",
                    message=f"Furnace dew point {dew_c:.1f} C outside {d_min:.0f} to {d_max:.0f} C window; hydrogen-embrittlement risk.",
                )
            )
    else:
        not_assessed.append("furnace:dew_point_c")

    # 3. Transfer & die-quench martensite transformation (CRITICAL_BLOCK on martensite loss)
    xfer_s = float(inp.transfer_time_s)
    max_xfer = active_profile.transfer_time_critical_max_s.max_value
    xfer_margin_s = (max_xfer - xfer_s) if max_xfer is not None else None
    assessed.append("quench:transfer_time_s")
    if max_xfer is not None and xfer_s > max_xfer:
        findings.append(
            EngineeringFinding(
                code="hot_stamp_transfer_time_exceeded",
                severity="CRITICAL_BLOCK",
                metric="transfer_time_s",
                observed_value=round(xfer_s, 3),
                limit_reference=f"<= {max_xfer} s (critical martensite ceiling)",
                message=f"Furnace-to-press transfer time {xfer_s:.2f} s exceeds {max_xfer:.2f} s limit; risks soft ferrite/bainite in crash part.",
            )
        )

    quench_cs = float(inp.quench_rate_c_per_s)
    min_quench = active_profile.quench_rate_critical_min_c_per_s.min_value
    quench_margin_cs = (quench_cs - min_quench) if min_quench is not None else None
    assessed.append("quench:cooling_rate_c_per_s")
    if min_quench is not None and quench_cs < min_quench:
        findings.append(
            EngineeringFinding(
                code="hot_stamp_quench_rate_below_critical",
                severity="CRITICAL_BLOCK",
                metric="quench_rate_c_per_s",
                observed_value=round(quench_cs, 2),
                limit_reference=f">= {min_quench} degC/s (critical CCT martensite threshold)",
                message=f"Die quench rate {quench_cs:.1f} C/s < {min_quench:.1f} C/s; risks soft ferrite/bainite in crash part.",
            )
        )

    if inp.blank_entry_temp_c is not None:
        entry_c = float(inp.blank_entry_temp_c)
        assessed.append("quench:blank_entry_temp_c")
        if active_profile.blank_entry_temp_min_c.min_value is not None and entry_c < active_profile.blank_entry_temp_min_c.min_value:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_low_blank_entry_temp",
                    severity="FAIL",
                    metric="blank_entry_temp_c",
                    observed_value=round(entry_c, 1),
                    limit_reference=f">= {active_profile.blank_entry_temp_min_c.min_value} degC ({active_profile.blank_entry_temp_min_c.validation_status})",
                    message=f"Blank die-entry temp {entry_c:.1f} C < {active_profile.blank_entry_temp_min_c.min_value:.0f} C; pre-quench transformation risk.",
                )
            )
    else:
        not_assessed.append("quench:blank_entry_temp_c")

    if inp.part_extraction_temp_c is not None:
        ext_c = float(inp.part_extraction_temp_c)
        assessed.append("quench:part_extraction_temp_c")
        if active_profile.part_extraction_temp_max_c.max_value is not None and ext_c > active_profile.part_extraction_temp_max_c.max_value:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_high_extraction_temp",
                    severity="FAIL",
                    metric="part_extraction_temp_c",
                    observed_value=round(ext_c, 1),
                    limit_reference=f"<= {active_profile.part_extraction_temp_max_c.max_value} degC ({active_profile.part_extraction_temp_max_c.validation_status})",
                    message=f"Part extraction temp {ext_c:.1f} C exceeds {active_profile.part_extraction_temp_max_c.max_value:.0f} C; distortion/self-tempering risk.",
                )
            )
    else:
        not_assessed.append("quench:part_extraction_temp_c")

    if inp.chiller_delta_t_c is not None:
        dt_c = float(inp.chiller_delta_t_c)
        assessed.append("quench:chiller_delta_t_c")
        if active_profile.chiller_delta_t_max_c.max_value is not None and dt_c > active_profile.chiller_delta_t_max_c.max_value:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_chiller_delta_t_exceeded",
                    severity="FAIL",
                    metric="chiller_delta_t_c",
                    observed_value=round(dt_c, 2),
                    limit_reference=f"<= {active_profile.chiller_delta_t_max_c.max_value} degC ({active_profile.chiller_delta_t_max_c.validation_status})",
                    message=f"Die chiller delta-T {dt_c:.1f} C exceeds {active_profile.chiller_delta_t_max_c.max_value:.1f} C limit; inspect cooling channels.",
                )
            )
    else:
        not_assessed.append("quench:chiller_delta_t_c")

    # 4. Optional press tonnage & metallurgical hardness
    press_util_pct: Optional[float] = None
    if inp.press_rated_capacity_kn is not None and inp.measured_press_load_kn is not None:
        load_kn = float(inp.measured_press_load_kn)
        press_util_pct = (load_kn / float(inp.press_rated_capacity_kn)) * 100.0
        assessed.append("press:load_utilization_pct")
        if press_util_pct > active_profile.press_overload_critical_pct:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_press_overload",
                    severity="CRITICAL_BLOCK",
                    metric="press_load_utilization_pct",
                    observed_value=round(press_util_pct, 2),
                    limit_reference=f"<= {active_profile.press_overload_critical_pct}% (critical rating)",
                    message=f"Hot-stamping press load {press_util_pct:.2f}% exceeds {active_profile.press_overload_critical_pct:.1f}% press rating.",
                )
            )
        elif active_profile.press_load_max_pct.max_value is not None and press_util_pct > active_profile.press_load_max_pct.max_value:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_press_load_limit_exceeded",
                    severity="FAIL",
                    metric="press_load_utilization_pct",
                    observed_value=round(press_util_pct, 2),
                    limit_reference=f"<= {active_profile.press_load_max_pct.max_value}% ({active_profile.press_load_max_pct.validation_status})",
                    message=f"Hot-stamping press load {press_util_pct:.2f}% exceeds {active_profile.press_load_max_pct.max_value:.1f}% limit.",
                )
            )
    else:
        not_assessed.append("press:load_utilization_pct")

    if inp.measured_hardness_hrc is not None:
        hrc_val = float(inp.measured_hardness_hrc)
        assessed.append("metallurgy:hardness_hrc")
        if active_profile.hardness_critical_min_hrc.min_value is not None and hrc_val < active_profile.hardness_critical_min_hrc.min_value:
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_hardness_below_martensite_spec",
                    severity="CRITICAL_BLOCK",
                    metric="measured_hardness_hrc",
                    observed_value=round(hrc_val, 2),
                    limit_reference=f">= {active_profile.hardness_critical_min_hrc.min_value} HRC (critical martensite spec)",
                    message=f"Measured hardness {hrc_val:.1f} HRC < {active_profile.hardness_critical_min_hrc.min_value:.1f} HRC; crash-structure martensite failure.",
                )
            )
    else:
        not_assessed.append("metallurgy:hardness_hrc")

    # 5. Post-processing 5-axis 3D laser trimming
    haz_um = float(inp.laser_haz_microcrack_um)
    max_haz = active_profile.laser_haz_microcrack_max_um.max_value
    assessed.append("laser:haz_microcrack_um")
    if max_haz is not None and haz_um > max_haz:
        findings.append(
            EngineeringFinding(
                code="laser_haz_microcrack_exceeded",
                severity="FAIL",
                metric="laser_haz_microcrack_um",
                observed_value=round(haz_um, 2),
                limit_reference=f"<= {max_haz} um ({active_profile.laser_haz_microcrack_max_um.validation_status})",
                message=f"3D laser HAZ micro-crack {haz_um:.1f} um > {max_haz:.1f} um limit; retune focal offset & N2 pressure.",
            )
        )

    if inp.laser_assist_gas_bar is not None:
        gas_bar = float(inp.laser_assist_gas_bar)
        assessed.append("laser:assist_gas_bar")
        if active_profile.laser_assist_gas_min_bar.min_value is not None and gas_bar < active_profile.laser_assist_gas_min_bar.min_value:
            findings.append(
                EngineeringFinding(
                    code="laser_assist_gas_pressure_low",
                    severity="FAIL",
                    metric="laser_assist_gas_bar",
                    observed_value=round(gas_bar, 2),
                    limit_reference=f">= {active_profile.laser_assist_gas_min_bar.min_value} bar ({active_profile.laser_assist_gas_min_bar.validation_status})",
                    message=f"3D laser N2 assist-gas pressure {gas_bar:.1f} bar < {active_profile.laser_assist_gas_min_bar.min_value:.1f} bar; edge oxidation/dross risk.",
                )
            )
    else:
        not_assessed.append("laser:assist_gas_bar")

    # 6. Production analytics & OEE
    cycle_time_s = 60.0 / float(inp.ideal_spm)
    jph_ideal = float(inp.ideal_spm) * 60.0
    avail = float(inp.availability_ratio)
    qual = float(inp.quality_ratio)
    theoretical_good_jph_at_ideal_speed = jph_ideal * avail * qual

    performance_ratio: Optional[float] = None
    oee_pct: Optional[float] = None
    actual_gross_jph_planned: Optional[float] = None
    actual_good_jph_planned: Optional[float] = None

    if inp.actual_gross_jph_running is not None:
        actual_run = float(inp.actual_gross_jph_running)
        raw_perf = actual_run / jph_ideal
        if raw_perf > 1.0:
            performance_ratio = 1.0
            production_measurement_status = "measured_actual_exceeds_ideal_capacity_capped"
            findings.append(
                EngineeringFinding(
                    code="hot_stamp_actual_rate_exceeds_ideal_capacity",
                    severity="WARN",
                    metric="actual_gross_jph_running",
                    observed_value=round(actual_run, 1),
                    limit_reference=f"<= {jph_ideal:.1f} JPH",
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
                    code="hot_stamp_low_oee",
                    severity="WARN",
                    metric="oee_pct",
                    observed_value=round(oee_pct, 2),
                    limit_reference=f">= {active_profile.oee_warn_below_pct.warn_below}% ({active_profile.oee_warn_below_pct.validation_status})",
                    message=f"Measured hot-stamping OEE {oee_pct:.2f}% is below {active_profile.oee_warn_below_pct.warn_below:.1f}% advisory target.",
                )
            )
    else:
        production_measurement_status = "incomplete_missing_actual_gross_jph_running"
        not_assessed.extend(["production:performance_ratio", "production:oee"])

    # Grade-specific informational advisory (INFO never downgrades PASS)
    if inp.material_grade == "usibor_2000":
        findings.append(
            EngineeringFinding(
                code="hot_stamp_uhss_2000_review",
                severity="INFO",
                metric="material_grade",
                observed_value=inp.material_grade,
                limit_reference="2000 MPa PHS grade advisory",
                message="Usibor 2000 PHS grade: verify hydrogen-embrittlement bendability and laser edge-cut quality.",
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
    }

    metrics: Dict[str, Any] = {
        "material_grade": inp.material_grade,
        "furnace_temp_c": round(f_temp, 2),
        "furnace_soak_time_s": round(float(inp.furnace_soak_time_s), 1) if inp.furnace_soak_time_s is not None else None,
        "furnace_dew_point_c": round(float(inp.furnace_dew_point_c), 2) if inp.furnace_dew_point_c is not None else None,
        "transfer_time_s": round(xfer_s, 3),
        "transfer_time_margin_s": round(xfer_margin_s, 3) if xfer_margin_s is not None else None,
        "blank_entry_temp_c": round(float(inp.blank_entry_temp_c), 1) if inp.blank_entry_temp_c is not None else None,
        "quench_rate_c_per_s": round(quench_cs, 2),
        "quench_rate_margin_c_per_s": round(quench_margin_cs, 2) if quench_margin_cs is not None else None,
        "part_extraction_temp_c": round(float(inp.part_extraction_temp_c), 1) if inp.part_extraction_temp_c is not None else None,
        "chiller_delta_t_c": round(float(inp.chiller_delta_t_c), 2) if inp.chiller_delta_t_c is not None else None,
        "measured_press_load_kn": round(float(inp.measured_press_load_kn), 2) if inp.measured_press_load_kn is not None else None,
        "measured_press_load_metric_tf": round(float(inp.measured_press_load_kn) / KN_PER_METRIC_TF, 2) if inp.measured_press_load_kn is not None else None,
        "press_load_utilization_pct": round(press_util_pct, 2) if press_util_pct is not None else None,
        "measured_hardness_hrc": round(float(inp.measured_hardness_hrc), 2) if inp.measured_hardness_hrc is not None else None,
        "laser_haz_microcrack_um": round(haz_um, 2),
        "laser_assist_gas_bar": round(float(inp.laser_assist_gas_bar), 2) if inp.laser_assist_gas_bar is not None else None,
        "ideal_spm": round(float(inp.ideal_spm), 2),
        "cycle_time_s": round(cycle_time_s, 2),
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
        "assessment_coverage": assessment_coverage,
    }

    provenance = CalculationProvenance(
        module_version=HOT_STAMPING_MODULE_VERSION,
        threshold_profile_version=active_profile.profile_version,
        boundary_convention="inclusive_pass_on_limits_critical_block_on_martensite_transfer_quench_hardness_press_overload_or_safety_interlocks",
        advisory_only=True,
        details={
            "process_classification": "hot_stamping_and_3d_laser",
            "material_grade": inp.material_grade,
            "canonical_input_units": CANONICAL_INPUT_UNITS,
            "calculation_boundaries": CALCULATION_BOUNDARIES,
            "assessment_completeness": assessment_coverage,
            "input_snapshot": asdict(inp),
        },
    )

    return HotStampingResult(status=status, metrics=metrics, findings=findings, provenance=provenance)
