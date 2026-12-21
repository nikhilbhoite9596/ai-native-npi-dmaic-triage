"""Stamping Tool & Die, Process & Manufacturing Physics Agent across all 5 press/laser lines.

Stage 3A Integration:
  - Delegates `blanking_line` evaluation to `engineering.blanking.evaluate_blanking`
    as the authoritative, deterministic, advisory-only blanking calculation engine.
  - Supports both full typed `blanking_inputs` (`BlankingInput` or dict) and legacy
    v4.2 `physics` dicts via an explicit, transparent adapter that quarantines
    synthetic reference-geometry outputs.
  - Preserves existing v4.2 behavior for transfer/progressive and hot
    stamping / 3D laser lines unchanged.

Stage 3B Integration:
  - Delegates `tandem_line` evaluation to `engineering.tandem.evaluate_tandem`
    as the authoritative, deterministic, advisory-only tandem stamping engine.
  - Supports both full typed `tandem_inputs` (`TandemInput` or dict) and legacy
    v4.2 `physics` dicts via an explicit adapter that quarantines all synthetic
    reference-geometry metrics to None.
  - Enforces tightening-only policy overrides, fail-safe `CRITICAL_BLOCK` on
    validation or unexpected runtime errors, and strict advisory-only boundaries
    with zero machine-control authority.

Stage 3C Integration:
  - Delegates `transfer_progressive_line` evaluation to `engineering.transfer.evaluate_transfer`
    as the authoritative, deterministic, advisory-only transfer stamping engine.
  - Supports both full typed `transfer_inputs` (`TransferInput` or dict) and legacy
    v4.2 `physics` dicts via an explicit adapter that quarantines all 32 synthetic
    reference-geometry metrics to None and isolates legacy findings/status to the
    two mapped legacy fields (`crank_angle_interlock_verified`, `fld_margin_pct`).
  - Enforces tightening-only policy overrides, fail-safe `CRITICAL_BLOCK` on
    validation or unexpected runtime errors, and strict advisory-only boundaries
    with zero machine-control authority.

Stage 3D Integration:
  - Delegates `hot_stamping_laser_line` evaluation to `engineering.hot_stamping.evaluate_hot_stamping`
    as the authoritative, deterministic, advisory-only PHS & 3D laser engine.
  - Supports both full typed `hot_stamping_inputs` (`HotStampingInput` or dict) and legacy
    v4.2 `physics` dicts via an explicit adapter that quarantines all 26 synthetic
    reference-geometry metrics to None and isolates legacy findings/status to the
    four mapped legacy fields (`furnace_temp_c`, `transfer_time_s`, `quench_rate_c_per_s`,
    `laser_haz_microcrack_um`).
  - Enforces tightening-only policy overrides, fail-safe `CRITICAL_BLOCK` on
    validation or unexpected runtime errors, and strict advisory-only boundaries
    with zero machine-control authority.
"""

from dataclasses import asdict, replace
from typing import Any, Dict, List, Tuple

from core.schemas import require_bool, require_finite_number
from engineering.blanking import (
    BlankingInput,
    BlankingThresholdProfile,
    default_blanking_profile,
    evaluate_blanking,
)
from engineering.tandem import (
    InterPressTransferInput,
    TandemInput,
    TandemStationInput,
    TandemThresholdProfile,
    default_tandem_profile,
    evaluate_tandem,
)
from engineering.transfer import (
    TransferInput,
    TransferStationInput,
    TransferThresholdProfile,
    default_transfer_profile,
    evaluate_transfer,
)
from engineering.hot_stamping import (
    HotStampingInput,
    HotStampingThresholdProfile,
    default_hot_stamping_profile,
    evaluate_hot_stamping,
)
from .base import AgentFinding, BaseAgent

_STATUS_SEVERITY: Dict[str, int] = {
    "PASS": 0,
    "WARN": 1,
    "FAIL": 2,
    "CRITICAL_BLOCK": 3,
}

# Explicit reference geometry used ONLY when adapting partial legacy v4.2 `physics` dicts.
_LEGACY_REFERENCE_GEOMETRY: Dict[str, Any] = {
    "material_family": "mild_steel",
    "sheet_thickness_mm": 1.0,
    "cut_perimeter_mm": 1000.0,
    "ultimate_tensile_mpa": 350.0,
    "clearance_basis": "per_side",
    "blank_camber_mm": 0.0,
    "nominal_feed_pitch_mm": 500.0,
    "actual_feed_pitch_mm": 500.0,
    "coil_width_mm": 1000.0,
    "blank_area_mm2": 400000.0,
    "blanks_per_pitch": 1,
    "press_rated_capacity_kn": None,
}

# Synthetic metrics derived from `_LEGACY_REFERENCE_GEOMETRY` that must be set to None
# in `legacy_v4_physics_adapter` mode so they cannot be mistaken for actual measurements.
_LEGACY_QUARANTINED_METRICS: Tuple[str, ...] = (
    "clearance_per_side_mm",
    "clearance_total_diametral_mm",
    "effective_shear_strength_mpa",
    "estimated_static_cutting_force_n",
    "estimated_static_cutting_force_kn",
    "estimated_static_cutting_force_metric_tf",
    "estimated_static_cutting_force_us_stf",
    "estimated_static_stripping_force_kn",
    "estimated_static_stripping_force_metric_tf",
    "estimated_static_stripping_force_us_stf",
    "estimated_static_required_force_kn",
    "estimated_static_required_force_metric_tf",
    "estimated_static_required_force_us_stf",
    "estimated_static_press_utilization_pct",
    "camber_mm_per_m",
    "feed_pitch_error_abs_mm",
    "feed_pitch_error_rel_pct",
    "material_utilization_pct",
    "engineered_scrap_pct",
    "blanks_per_pitch",
)


def _merge_status(current: str, incoming: str) -> str:
    """Conservatively merges statuses so a stricter engineering status is never downgraded."""
    return incoming if _STATUS_SEVERITY.get(incoming, 0) > _STATUS_SEVERITY.get(current, 0) else current


def _build_blanking_profile(policy: Dict[str, Any]) -> BlankingThresholdProfile:
    """Builds the active blanking threshold profile, allowing only valid tightening overrides.

    Enforces: 0 < blanking_max_burr_pct <= default_profile.burr_max_pct.max_value
    so policy configurations cannot bypass validation or silently weaken engineering safeguards.
    """
    if not isinstance(policy, dict):
        raise TypeError(f"policy must be a dict; got {type(policy).__name__}.")

    profile = default_blanking_profile()
    if "blanking_max_burr_pct" not in policy:
        return profile

    default_max_burr = profile.burr_max_pct.max_value
    max_burr = require_finite_number(
        policy["blanking_max_burr_pct"],
        "policy.blanking_max_burr_pct",
        min_value=0.0,
        min_inclusive=False,
        max_value=default_max_burr,
        max_inclusive=True,
    )
    if max_burr == default_max_burr:
        return profile

    updated_burr_spec = replace(
        profile.burr_max_pct,
        max_value=max_burr,
        source=f"Policy override (blanking_max_burr_pct={max_burr}%); {profile.burr_max_pct.source}",
    )
    return replace(
        profile,
        profile_version=f"{profile.profile_version}+policy_override",
        burr_max_pct=updated_burr_spec,
    )


def map_scenario_to_blanking_input(
    scenario: Dict[str, Any],
) -> Tuple[BlankingInput, str, Dict[str, Any]]:
    """Maps a scenario payload to a typed `BlankingInput`.

    Returns:
        (blanking_input, input_mode, adapter_metadata)

    Raises:
        TypeError or ValueError when required typed fields are invalid or missing.
    """
    if "blanking_inputs" in scenario and scenario["blanking_inputs"] is not None:
        raw = scenario["blanking_inputs"]
        if isinstance(raw, BlankingInput):
            return raw, "typed_blanking_inputs", {}
        if isinstance(raw, dict):
            return BlankingInput(**raw), "typed_blanking_inputs", {}
        raise TypeError(
            f"scenario['blanking_inputs'] must be a BlankingInput or dict; got {type(raw).__name__}."
        )

    # Legacy v4.2 `physics` dict adapter (backward compatibility)
    phys = scenario.get("physics", {})
    if not isinstance(phys, dict):
        raise TypeError(f"scenario['physics'] must be a dict; got {type(phys).__name__}.")

    burr_pct = require_finite_number(
        phys.get("burr_pct_of_gauge", 0.0),
        "physics.burr_pct_of_gauge",
        min_value=0.0,
    )
    clearance_pct = require_finite_number(
        phys.get("blade_clearance_pct", 8.0),
        "physics.blade_clearance_pct",
        min_value=0.0,
        min_inclusive=False,
    )
    coil_edge_dent = require_bool(
        phys.get("coil_edge_dent_detected", False),
        "physics.coil_edge_dent_detected",
    )

    ref_t = _LEGACY_REFERENCE_GEOMETRY["sheet_thickness_mm"]
    mapped = BlankingInput(
        material_family=_LEGACY_REFERENCE_GEOMETRY["material_family"],
        sheet_thickness_mm=ref_t,
        cut_perimeter_mm=_LEGACY_REFERENCE_GEOMETRY["cut_perimeter_mm"],
        ultimate_tensile_mpa=_LEGACY_REFERENCE_GEOMETRY["ultimate_tensile_mpa"],
        clearance_value_mm=(clearance_pct / 100.0) * ref_t,
        clearance_basis=_LEGACY_REFERENCE_GEOMETRY["clearance_basis"],
        measured_burr_height_mm=(burr_pct / 100.0) * ref_t,
        blank_camber_mm=_LEGACY_REFERENCE_GEOMETRY["blank_camber_mm"],
        nominal_feed_pitch_mm=_LEGACY_REFERENCE_GEOMETRY["nominal_feed_pitch_mm"],
        actual_feed_pitch_mm=_LEGACY_REFERENCE_GEOMETRY["actual_feed_pitch_mm"],
        coil_width_mm=_LEGACY_REFERENCE_GEOMETRY["coil_width_mm"],
        blank_area_mm2=_LEGACY_REFERENCE_GEOMETRY["blank_area_mm2"],
        coil_edge_damage_detected=coil_edge_dent,
        blanks_per_pitch=_LEGACY_REFERENCE_GEOMETRY["blanks_per_pitch"],
        press_rated_capacity_kn=_LEGACY_REFERENCE_GEOMETRY["press_rated_capacity_kn"],
    )
    adapter_meta = {
        "legacy_fields_mapped": [
            "burr_pct_of_gauge",
            "blade_clearance_pct",
            "coil_edge_dent_detected",
        ],
        "reference_defaults_applied": sorted(_LEGACY_REFERENCE_GEOMETRY.keys()),
        "quarantined_reference_metrics": list(_LEGACY_QUARANTINED_METRICS),
        "note": (
            "Legacy v4.2 partial physics dict adapted with unit-gauge reference geometry; "
            "synthetic force, press utilization, camber, feed-pitch, and nesting metrics are "
            "suppressed (None). Provide `blanking_inputs` for full press/die force and nesting calculations."
        ),
    }
    return mapped, "legacy_v4_physics_adapter", adapter_meta


# Synthetic tandem metrics derived from reference geometry that must be set to None
# in `legacy_v4_tandem_physics_adapter` mode so they cannot be mistaken for live measurements.
_LEGACY_TANDEM_QUARANTINED_METRICS: Tuple[str, ...] = (
    "station_count",
    "bottleneck_station_id",
    "bottleneck_cycle_time_s",
    "line_balance_efficiency_pct",
    "ideal_spm",
    "ideal_jph",
    "target_jph",
    "theoretical_good_jph_at_ideal_speed",
    "actual_gross_jph_running",
    "actual_gross_jph_planned",
    "actual_good_jph_planned",
    "availability_ratio",
    "performance_ratio",
    "quality_ratio",
    "oee_pct",
    "production_measurement_status",
    "max_station_load_utilization_pct",
    "max_station_energy_utilization_pct",
    "max_corner_imbalance_pct",
    "min_transfer_margin_s",
    "max_transfer_position_error_mm",
    "max_transfer_orientation_error_deg",
    "nominal_binder_pressure_mpa",
    "primary_draw_station_id",
    "all_draw_station_ids",
    "cushion_to_draw_force_ratio_pct",
    "cushion_to_draw_ratios_by_station",
    "cushion_zone_imbalance_pct",
    "cushion_zone_utilization_pct",
    "measured_thinning_pct",
    "fld_safety_margin_pct",
    "draw_in_asymmetry_mm",
    "measured_springback_deg",
    "flange_deviation_mm",
    "dimensional_cpk",
    "stations",
    "transfers",
    "assessment_coverage",
)

# Finding codes genuinely attributable to the four mapped legacy v4.2 tandem fields.
# All other findings (derived from synthetic reference stations, transfers, cushion,
# forming, or throughput defaults) are suppressed in legacy adapter mode.
_LEGACY_TANDEM_ALLOWED_FINDING_CODES: Tuple[str, ...] = (
    "tandem_double_blank_sensor_bypassed",
    "tandem_part_in_die_sensor_fault",
    "tandem_transfer_interlock_fault",
    "tandem_class_a_cosmetic_defect",
)


def _build_tandem_profile(policy: Dict[str, Any]) -> TandemThresholdProfile:
    """Builds the active tandem threshold profile, allowing only valid tightening overrides.

    Supported optional policy keys (tightening-only):
      - `tandem_max_station_load_pct`: 0 < val <= default_profile.station_load_max_pct.max_value (85.0)
      - `tandem_min_transfer_margin_s`: val >= default_profile.transfer_margin_min_s.min_value (0.20)
    """
    if not isinstance(policy, dict):
        raise TypeError(f"policy must be a dict; got {type(policy).__name__}.")

    profile = default_tandem_profile()
    modified = False

    if "tandem_max_station_load_pct" in policy:
        default_max_load = profile.station_load_max_pct.max_value
        max_load = require_finite_number(
            policy["tandem_max_station_load_pct"],
            "policy.tandem_max_station_load_pct",
            min_value=0.0,
            min_inclusive=False,
            max_value=default_max_load,
            max_inclusive=True,
        )
        if max_load != default_max_load:
            updated_load = replace(
                profile.station_load_max_pct,
                max_value=max_load,
                source=f"Policy override (tandem_max_station_load_pct={max_load}%); {profile.station_load_max_pct.source}",
            )
            profile = replace(profile, station_load_max_pct=updated_load)
            modified = True

    if "tandem_min_transfer_margin_s" in policy:
        default_min_margin = profile.transfer_margin_min_s.min_value
        min_margin = require_finite_number(
            policy["tandem_min_transfer_margin_s"],
            "policy.tandem_min_transfer_margin_s",
            min_value=default_min_margin,
            min_inclusive=True,
        )
        if min_margin != default_min_margin:
            updated_margin = replace(
                profile.transfer_margin_min_s,
                min_value=min_margin,
                source=f"Policy override (tandem_min_transfer_margin_s={min_margin} s); {profile.transfer_margin_min_s.source}",
            )
            profile = replace(profile, transfer_margin_min_s=updated_margin)
            modified = True

    if modified:
        profile = replace(profile, profile_version=f"{profile.profile_version}+policy_override")
    return profile


def _coerce_tandem_station(raw: Any, idx: int) -> TandemStationInput:
    if isinstance(raw, TandemStationInput):
        return raw
    if not isinstance(raw, dict):
        raise TypeError(f"tandem_inputs['stations'][{idx}] must be TandemStationInput or dict; got {type(raw).__name__}.")
    d = dict(raw)
    if "corner_loads_kn" in d and isinstance(d["corner_loads_kn"], list):
        d["corner_loads_kn"] = tuple(d["corner_loads_kn"])
    return TandemStationInput(**d)


def _coerce_tandem_transfer(raw: Any, idx: int) -> InterPressTransferInput:
    if isinstance(raw, InterPressTransferInput):
        return raw
    if not isinstance(raw, dict):
        raise TypeError(
            f"tandem_inputs['transfers'][{idx}] must be InterPressTransferInput or dict; got {type(raw).__name__}."
        )
    return InterPressTransferInput(**raw)


def map_scenario_to_tandem_input(
    scenario: Dict[str, Any],
) -> Tuple[TandemInput, str, Dict[str, Any]]:
    """Maps a scenario payload to a typed `TandemInput`.

    Returns:
        (tandem_input, input_mode, adapter_metadata)

    Raises:
        TypeError or ValueError when required typed fields are invalid or missing.
    """
    if "tandem_inputs" in scenario and scenario["tandem_inputs"] is not None:
        raw = scenario["tandem_inputs"]
        if isinstance(raw, TandemInput):
            return raw, "typed_tandem_inputs", {}
        if isinstance(raw, dict):
            d = dict(raw)
            if "stations" in d:
                if not isinstance(d["stations"], (list, tuple)):
                    raise TypeError(
                        f"tandem_inputs['stations'] must be a tuple or list; got {type(d['stations']).__name__}."
                    )
                d["stations"] = tuple(_coerce_tandem_station(st, i) for i, st in enumerate(d["stations"]))
            if "transfers" in d:
                if not isinstance(d["transfers"], (list, tuple)):
                    raise TypeError(
                        f"tandem_inputs['transfers'] must be a tuple or list; got {type(d['transfers']).__name__}."
                    )
                d["transfers"] = tuple(_coerce_tandem_transfer(tr, i) for i, tr in enumerate(d["transfers"]))
            if "cushion_zone_forces_kn" in d and isinstance(d["cushion_zone_forces_kn"], list):
                d["cushion_zone_forces_kn"] = tuple(d["cushion_zone_forces_kn"])
            if "cushion_zone_rated_kn" in d and isinstance(d["cushion_zone_rated_kn"], list):
                d["cushion_zone_rated_kn"] = tuple(d["cushion_zone_rated_kn"])
            return TandemInput(**d), "typed_tandem_inputs", {}
        raise TypeError(
            f"scenario['tandem_inputs'] must be a TandemInput or dict; got {type(raw).__name__}."
        )

    # Legacy v4.2 `physics` dict adapter (backward compatibility with metric quarantine)
    phys = scenario.get("physics", {})
    if not isinstance(phys, dict):
        raise TypeError(f"scenario['physics'] must be a dict; got {type(phys).__name__}.")

    double_blank = require_bool(
        phys.get("double_blank_sensor_bypassed", False),
        "physics.double_blank_sensor_bypassed",
    )
    part_in_die = require_bool(
        phys.get("part_in_die_sensor_fault", False),
        "physics.part_in_die_sensor_fault",
    )
    xfer_interlock = require_bool(
        phys.get("transfer_interlock_fault", False),
        "physics.transfer_interlock_fault",
    )
    cosmetic = phys.get("class_a_cosmetic_defect", None)
    if cosmetic is not None and not isinstance(cosmetic, str):
        raise TypeError(
            f"physics.class_a_cosmetic_defect must be str or None; got {type(cosmetic).__name__}."
        )

    # Benign 2-station reference geometry; all metrics derived from it are quarantined to None before exposure.
    ref_stations = (
        TandemStationInput(
            station_id="REF_OP10_DRAW",
            operation_type="draw",
            rated_capacity_kn=10000.0,
            measured_peak_load_kn=5000.0,
            corner_loads_kn=(1250.0, 1250.0, 1250.0, 1250.0),
            cycle_time_s=4.0,
        ),
        TandemStationInput(
            station_id="REF_OP20_TRIM",
            operation_type="trim_pierce",
            rated_capacity_kn=10000.0,
            measured_peak_load_kn=5000.0,
            corner_loads_kn=(1250.0, 1250.0, 1250.0, 1250.0),
            cycle_time_s=4.0,
        ),
    )
    ref_transfers = (
        InterPressTransferInput(
            from_station_id="REF_OP10_DRAW",
            to_station_id="REF_OP20_TRIM",
            transfer_time_s=2.0,
            available_window_s=2.5,
            position_error_x_mm=0.0,
            position_error_y_mm=0.0,
            orientation_error_deg=0.0,
            buffer_wip_count=0,
            buffer_capacity=1,
        ),
    )
    mapped = TandemInput(
        material_family="mild_steel",
        sheet_thickness_mm=1.0,
        ultimate_tensile_mpa=350.0,
        stations=ref_stations,
        transfers=ref_transfers,
        cushion_force_kn=1000.0,
        binder_contact_area_mm2=250000.0,
        measured_thinning_pct=10.0,
        fld_safety_margin_pct=25.0,
        double_blank_sensor_bypassed=double_blank,
        availability_ratio=1.0,
        quality_ratio=1.0,
        part_in_die_sensor_fault=part_in_die,
        transfer_interlock_fault=xfer_interlock,
        class_a_cosmetic_defect=cosmetic,
    )
    adapter_meta = {
        "legacy_fields_mapped": [
            "double_blank_sensor_bypassed",
            "part_in_die_sensor_fault",
            "transfer_interlock_fault",
            "class_a_cosmetic_defect",
        ],
        "reference_defaults_applied": [
            "material_family",
            "sheet_thickness_mm",
            "ultimate_tensile_mpa",
            "stations",
            "transfers",
            "cushion_force_kn",
            "binder_contact_area_mm2",
            "measured_thinning_pct",
            "fld_safety_margin_pct",
            "availability_ratio",
            "quality_ratio",
        ],
        "quarantined_reference_metrics": list(_LEGACY_TANDEM_QUARANTINED_METRICS),
        "allowed_legacy_finding_codes": list(_LEGACY_TANDEM_ALLOWED_FINDING_CODES),
        "note": (
            "Legacy v4.2 partial tandem physics dict adapted with benign 2-station reference geometry; "
            "all synthetic metrics are suppressed (None), and any findings or status derived from "
            "synthetic reference geometry are quarantined and excluded from agent status and findings. "
            "Provide `tandem_inputs` for full multi-press tandem engineering evaluation."
        ),
    }
    return mapped, "legacy_v4_tandem_physics_adapter", adapter_meta


# Synthetic transfer metrics derived from reference geometry that must be set to None
# in `legacy_v4_transfer_physics_adapter` mode so they cannot be mistaken for live measurements.
_LEGACY_TRANSFER_QUARANTINED_METRICS: Tuple[str, ...] = (
    "station_count",
    "total_press_load_kn",
    "total_press_load_metric_tf",
    "total_press_load_us_stf",
    "press_load_utilization_pct",
    "max_station_load_utilization_pct",
    "center_of_pressure_x_mm",
    "overturning_moment_x_knm",
    "eccentric_moment_utilization_pct",
    "press_energy_utilization_pct",
    "ideal_spm",
    "cycle_time_s",
    "crank_angle_margin_deg",
    "crank_angle_margin_s",
    "transfer_pitch_error_abs_mm",
    "transfer_pitch_error_rel_pct",
    "ideal_jph",
    "theoretical_good_jph_at_ideal_speed",
    "actual_gross_jph_running",
    "actual_gross_jph_planned",
    "actual_good_jph_planned",
    "availability_ratio",
    "performance_ratio",
    "quality_ratio",
    "oee_pct",
    "production_measurement_status",
    "measured_thinning_pct",
    "measured_springback_deg",
    "flange_deviation_mm",
    "dimensional_cpk",
    "stations",
    "assessment_coverage",
)

# Finding codes genuinely attributable to the two mapped legacy v4.2 transfer fields
# (`crank_angle_interlock_verified`, `fld_margin_pct`). All other findings derived from
# synthetic reference stations, crank window, thinning, or throughput defaults are
# suppressed in legacy adapter mode.
_LEGACY_TRANSFER_ALLOWED_FINDING_CODES: Tuple[str, ...] = (
    "transfer_crank_angle_interlock_unverified",
    "transfer_low_fld_margin",
)


def _build_transfer_profile(policy: Dict[str, Any]) -> TransferThresholdProfile:
    """Builds the active transfer threshold profile, allowing only valid tightening overrides.

    Supported optional policy keys (tightening-only):
      - `transfer_max_press_load_pct`: 0 < val <= default_profile.press_load_max_pct.max_value (85.0)
      - `transfer_min_crank_angle_margin_deg`: default (15.0) <= val <= 180.0
      - `transfer_min_fld_margin_pct`: default (15.0) <= val <= 100.0
    """
    if not isinstance(policy, dict):
        raise TypeError(f"policy must be a dict; got {type(policy).__name__}.")

    profile = default_transfer_profile()
    modified = False

    if "transfer_max_press_load_pct" in policy:
        default_max_load = profile.press_load_max_pct.max_value
        max_load = require_finite_number(
            policy["transfer_max_press_load_pct"],
            "policy.transfer_max_press_load_pct",
            min_value=0.0,
            min_inclusive=False,
            max_value=default_max_load,
            max_inclusive=True,
        )
        if max_load != default_max_load:
            updated_load = replace(
                profile.press_load_max_pct,
                max_value=max_load,
                source=f"Policy override (transfer_max_press_load_pct={max_load}%); {profile.press_load_max_pct.source}",
            )
            profile = replace(profile, press_load_max_pct=updated_load)
            modified = True

    if "transfer_min_crank_angle_margin_deg" in policy:
        default_min_crank = profile.crank_angle_margin_min_deg.min_value
        min_crank = require_finite_number(
            policy["transfer_min_crank_angle_margin_deg"],
            "policy.transfer_min_crank_angle_margin_deg",
            min_value=default_min_crank,
            min_inclusive=True,
            max_value=180.0,
            max_inclusive=True,
        )
        if min_crank != default_min_crank:
            updated_crank = replace(
                profile.crank_angle_margin_min_deg,
                min_value=min_crank,
                source=f"Policy override (transfer_min_crank_angle_margin_deg={min_crank} deg); {profile.crank_angle_margin_min_deg.source}",
            )
            profile = replace(profile, crank_angle_margin_min_deg=updated_crank)
            modified = True

    if "transfer_min_fld_margin_pct" in policy:
        default_min_fld = profile.fld_margin_min_pct.min_value
        min_fld = require_finite_number(
            policy["transfer_min_fld_margin_pct"],
            "policy.transfer_min_fld_margin_pct",
            min_value=default_min_fld,
            min_inclusive=True,
            max_value=100.0,
            max_inclusive=True,
        )
        if min_fld != default_min_fld:
            updated_fld = replace(
                profile.fld_margin_min_pct,
                min_value=min_fld,
                source=f"Policy override (transfer_min_fld_margin_pct={min_fld}%); {profile.fld_margin_min_pct.source}",
            )
            profile = replace(profile, fld_margin_min_pct=updated_fld)
            modified = True

    if modified:
        profile = replace(profile, profile_version=f"{profile.profile_version}+policy_override")
    return profile


def _coerce_transfer_station(raw: Any, idx: int) -> TransferStationInput:
    if isinstance(raw, TransferStationInput):
        return raw
    if not isinstance(raw, dict):
        raise TypeError(
            f"transfer_inputs['stations'][{idx}] must be TransferStationInput or dict; got {type(raw).__name__}."
        )
    return TransferStationInput(**raw)


def map_scenario_to_transfer_input(
    scenario: Dict[str, Any],
) -> Tuple[TransferInput, str, Dict[str, Any]]:
    """Maps a scenario payload to a typed `TransferInput`.

    Returns:
        (transfer_input, input_mode, adapter_metadata)

    Raises:
        TypeError or ValueError when required typed fields are invalid or missing.
    """
    if "transfer_inputs" in scenario and scenario["transfer_inputs"] is not None:
        raw = scenario["transfer_inputs"]
        if isinstance(raw, TransferInput):
            return raw, "typed_transfer_inputs", {}
        if isinstance(raw, dict):
            d = dict(raw)
            if "stations" in d:
                if not isinstance(d["stations"], (list, tuple)):
                    raise TypeError(
                        f"transfer_inputs['stations'] must be a tuple or list; got {type(d['stations']).__name__}."
                    )
                d["stations"] = tuple(_coerce_transfer_station(st, i) for i, st in enumerate(d["stations"]))
            return TransferInput(**d), "typed_transfer_inputs", {}
        raise TypeError(
            f"scenario['transfer_inputs'] must be a TransferInput or dict; got {type(raw).__name__}."
        )

    # Legacy v4.2 `physics` dict adapter (backward compatibility with metric & finding quarantine)
    phys = scenario.get("physics", {})
    if not isinstance(phys, dict):
        raise TypeError(f"scenario['physics'] must be a dict; got {type(phys).__name__}.")

    crank_ok = require_bool(
        phys.get("crank_angle_interlock_verified", True),
        "physics.crank_angle_interlock_verified",
    )
    fld_margin = require_finite_number(
        phys.get("fld_margin_pct", 25.0),
        "physics.fld_margin_pct",
    )

    ref_stations = (
        TransferStationInput(
            station_id="REF-ST1",
            operation_type="draw",
            measured_load_kn=3500.0,
            x_position_mm=-400.0,
            station_rated_capacity_kn=8000.0,
        ),
        TransferStationInput(
            station_id="REF-ST2",
            operation_type="trim_pierce",
            measured_load_kn=3500.0,
            x_position_mm=400.0,
            station_rated_capacity_kn=8000.0,
        ),
    )

    transfer_input = TransferInput(
        material_family="mild_steel",
        sheet_thickness_mm=1.0,
        ultimate_tensile_mpa=350.0,
        press_rated_capacity_kn=30000.0,
        stations=ref_stations,
        ideal_spm=20.0,
        available_crank_window_deg=200.0,
        required_transfer_angle_deg=176.0,
        crank_angle_interlock_verified=crank_ok,
        measured_thinning_pct=12.0,
        fld_safety_margin_pct=fld_margin,
        availability_ratio=0.92,
        quality_ratio=0.99,
        part_in_station_sensor_fault=False,
        finger_clamp_fault=False,
        double_blank_detected=False,
    )

    adapter_meta = {
        "adapter_reason": (
            "Legacy v4.2 transfer_progressive_line scenario omitted `transfer_inputs`; "
            "adapted `crank_angle_interlock_verified` and `fld_margin_pct` with explicit "
            "2-station mild-steel reference geometry and quarantined all synthetic metrics/findings."
        ),
        "mapped_legacy_fields": {
            "crank_angle_interlock_verified": crank_ok,
            "fld_margin_pct": fld_margin,
        },
        "synthetic_reference_defaults": {
            "material_family": "mild_steel",
            "sheet_thickness_mm": 1.0,
            "ultimate_tensile_mpa": 350.0,
            "press_rated_capacity_kn": 30000.0,
            "station_count": 2,
            "ideal_spm": 20.0,
            "available_crank_window_deg": 200.0,
            "required_transfer_angle_deg": 176.0,
            "measured_thinning_pct": 12.0,
        },
        "quarantined_synthetic_metrics": list(_LEGACY_TRANSFER_QUARANTINED_METRICS),
    }
    return transfer_input, "legacy_v4_transfer_physics_adapter", adapter_meta



# Synthetic hot-stamping metrics derived from reference defaults that must be set to None
# in `legacy_v4_hot_stamping_physics_adapter` mode.
_LEGACY_HOT_STAMPING_QUARANTINED_METRICS: Tuple[str, ...] = (
    "material_grade",
    "furnace_soak_time_s",
    "furnace_dew_point_c",
    "transfer_time_margin_s",
    "blank_entry_temp_c",
    "quench_rate_margin_c_per_s",
    "part_extraction_temp_c",
    "chiller_delta_t_c",
    "measured_press_load_kn",
    "measured_press_load_metric_tf",
    "press_load_utilization_pct",
    "measured_hardness_hrc",
    "laser_assist_gas_bar",
    "ideal_spm",
    "cycle_time_s",
    "ideal_jph",
    "theoretical_good_jph_at_ideal_speed",
    "actual_gross_jph_running",
    "actual_gross_jph_planned",
    "actual_good_jph_planned",
    "availability_ratio",
    "performance_ratio",
    "quality_ratio",
    "oee_pct",
    "production_measurement_status",
    "assessment_coverage",
)

_LEGACY_HOT_STAMPING_ALLOWED_FINDING_CODES: Tuple[str, ...] = (
    "hot_stamp_furnace_temp_out_of_window",
    "hot_stamp_transfer_time_exceeded",
    "hot_stamp_quench_rate_below_critical",
    "laser_haz_microcrack_exceeded",
)


def _build_hot_stamping_profile(policy: Dict[str, Any]) -> HotStampingThresholdProfile:
    """Builds the active hot-stamping threshold profile, allowing only valid tightening overrides.

    Supported optional policy keys (tightening-only):
      - `hot_stamp_max_transfer_sec`: 0 < val <= default (7.0)
      - `laser_max_haz_um`: 0 < val <= default (50.0)
      - `hot_stamp_min_quench_rate_c_per_s`: val >= default (27.0)
    """
    if not isinstance(policy, dict):
        raise TypeError(f"policy must be a dict; got {type(policy).__name__}.")

    profile = default_hot_stamping_profile()
    modified = False

    if "hot_stamp_max_transfer_sec" in policy:
        default_xfer = profile.transfer_time_critical_max_s.max_value
        max_xfer = require_finite_number(
            policy["hot_stamp_max_transfer_sec"],
            "policy.hot_stamp_max_transfer_sec",
            min_value=0.0,
            min_inclusive=False,
            max_value=default_xfer,
            max_inclusive=True,
        )
        if max_xfer != default_xfer:
            updated_xfer = replace(
                profile.transfer_time_critical_max_s,
                max_value=max_xfer,
                source=f"Policy override (hot_stamp_max_transfer_sec={max_xfer} s); {profile.transfer_time_critical_max_s.source}",
            )
            profile = replace(profile, transfer_time_critical_max_s=updated_xfer)
            modified = True

    if "laser_max_haz_um" in policy:
        default_haz = profile.laser_haz_microcrack_max_um.max_value
        max_haz = require_finite_number(
            policy["laser_max_haz_um"],
            "policy.laser_max_haz_um",
            min_value=0.0,
            min_inclusive=False,
            max_value=default_haz,
            max_inclusive=True,
        )
        if max_haz != default_haz:
            updated_haz = replace(
                profile.laser_haz_microcrack_max_um,
                max_value=max_haz,
                source=f"Policy override (laser_max_haz_um={max_haz} um); {profile.laser_haz_microcrack_max_um.source}",
            )
            profile = replace(profile, laser_haz_microcrack_max_um=updated_haz)
            modified = True

    if "hot_stamp_min_quench_rate_c_per_s" in policy:
        default_quench = profile.quench_rate_critical_min_c_per_s.min_value
        min_quench = require_finite_number(
            policy["hot_stamp_min_quench_rate_c_per_s"],
            "policy.hot_stamp_min_quench_rate_c_per_s",
            min_value=default_quench,
            min_inclusive=True,
        )
        if min_quench != default_quench:
            updated_quench = replace(
                profile.quench_rate_critical_min_c_per_s,
                min_value=min_quench,
                source=f"Policy override (hot_stamp_min_quench_rate_c_per_s={min_quench} C/s); {profile.quench_rate_critical_min_c_per_s.source}",
            )
            profile = replace(profile, quench_rate_critical_min_c_per_s=updated_quench)
            modified = True

    if modified:
        profile = replace(profile, profile_version=f"{profile.profile_version}+policy_override")
    return profile


def map_scenario_to_hot_stamping_input(
    scenario: Dict[str, Any],
) -> Tuple[HotStampingInput, str, Dict[str, Any]]:
    """Maps a scenario payload to a typed `HotStampingInput`."""
    if "hot_stamping_inputs" in scenario and scenario["hot_stamping_inputs"] is not None:
        raw = scenario["hot_stamping_inputs"]
        if isinstance(raw, HotStampingInput):
            return raw, "typed_hot_stamping_inputs", {}
        if isinstance(raw, dict):
            return HotStampingInput(**dict(raw)), "typed_hot_stamping_inputs", {}
        raise TypeError(
            f"scenario['hot_stamping_inputs'] must be a HotStampingInput or dict; got {type(raw).__name__}."
        )

    phys = scenario.get("physics", {})
    if not isinstance(phys, dict):
        raise TypeError(f"scenario['physics'] must be a dict; got {type(phys).__name__}.")

    furnace_c = require_finite_number(phys.get("furnace_temp_c", 930.0), "physics.furnace_temp_c")
    transfer_s = require_finite_number(phys.get("transfer_time_s", 5.5), "physics.transfer_time_s")
    quench_cs = require_finite_number(phys.get("quench_rate_c_per_s", 35.0), "physics.quench_rate_c_per_s")
    haz_um = require_finite_number(phys.get("laser_haz_microcrack_um", 20.0), "physics.laser_haz_microcrack_um")

    hs_input = HotStampingInput(
        material_grade="22mnb5_alsi",
        sheet_thickness_mm=1.5,
        furnace_temp_c=furnace_c,
        transfer_time_s=transfer_s,
        quench_rate_c_per_s=quench_cs,
        laser_haz_microcrack_um=haz_um,
        ideal_spm=3.0,
        availability_ratio=0.90,
        quality_ratio=0.98,
    )
    adapter_meta = {
        "adapter_reason": (
            "Legacy v4.2 hot_stamping_laser_line scenario omitted `hot_stamping_inputs`; "
            "adapted `furnace_temp_c`, `transfer_time_s`, `quench_rate_c_per_s`, and "
            "`laser_haz_microcrack_um` with explicit 22MnB5 AlSi reference defaults and "
            "quarantined all synthetic metrics/findings."
        ),
        "mapped_legacy_fields": {
            "furnace_temp_c": furnace_c,
            "transfer_time_s": transfer_s,
            "quench_rate_c_per_s": quench_cs,
            "laser_haz_microcrack_um": haz_um,
        },
        "synthetic_reference_defaults": {
            "material_grade": "22mnb5_alsi",
            "sheet_thickness_mm": 1.5,
            "ideal_spm": 3.0,
            "availability_ratio": 0.90,
            "quality_ratio": 0.98,
        },
        "quarantined_synthetic_metrics": list(_LEGACY_HOT_STAMPING_QUARANTINED_METRICS),
    }
    return hs_input, "legacy_v4_hot_stamping_physics_adapter", adapter_meta


class ToolDiePhysicsAgent(BaseAgent):
    name = "tool_die_physics_agent"
    skill_name = "stamping-formability"
    roles = ["Tool & Die Engineer", "Process Engineer", "Manufacturing Engineer"]

    def analyze(self, scenario: Dict[str, Any], policy: Dict[str, Any]) -> AgentFinding:
        line = scenario.get("line_type", "transfer_progressive_line")
        phys = scenario.get("physics", {})
        status = "PASS"
        recs: List[str] = []
        metrics: Dict[str, Any] = {"line_type": line}
        conf = 0.93

        # Map primary skill dynamically to line domain
        skill_map = {
            "blanking_line": "blanking-line-ops",
            "tandem_line": "tandem-line-ops",
            "transfer_progressive_line": "stamping-formability",
            "hot_stamping_laser_line": "hot-stamping-laser-ops",
        }
        skill_used = skill_map.get(line, self.skill_name)

        # Common die checks
        if isinstance(phys, dict) and "blueing_pct" in phys:
            blue = float(phys["blueing_pct"])
            metrics["blueing_pct"] = blue
            if blue < 85.0:
                status = _merge_status(status, "WARN")
                recs.append(f"Die binder blueing {blue:.0f}% < 85%; return to spotting press.")

        if isinstance(phys, dict) and phys.get("recast_layer_unremoved"):
            status = _merge_status(status, "FAIL")
            recs.append("Wire-EDM recast layer not skim-cut; high risk of trim-steel micro-chipping.")

        # Blanking line physics — delegated to authoritative `engineering/blanking.py`
        if line == "blanking_line":
            try:
                blanking_input, input_mode, adapter_meta = map_scenario_to_blanking_input(scenario)
                profile = _build_blanking_profile(policy)
                result = evaluate_blanking(blanking_input, profile=profile)
            except (TypeError, ValueError) as exc:
                # Fail-safe hard block when invalid/corrupted engineering inputs or policy prevent calculation
                metrics.update(
                    {
                        "advisory_only": True,
                        "validation_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_validation_failure",
                    }
                )
                recs.append(
                    f"Invalid blanking engineering input or policy ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): invalid blanking input ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )
            except Exception as exc:
                # Fail-safe hard block for unexpected runtime errors (intentionally excludes BaseException)
                metrics.update(
                    {
                        "advisory_only": True,
                        "unexpected_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_unexpected_exception",
                    }
                )
                recs.append(
                    f"Unexpected blanking evaluation error ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): unexpected blanking error ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )

            # Never override calculator findings or invent probabilistic confidence scores
            status = _merge_status(status, result.status)
            provenance_dict = asdict(result.provenance)
            provenance_dict["input_mode"] = input_mode
            if adapter_meta:
                provenance_dict["adapter_metadata"] = adapter_meta

            exposed_metrics = dict(result.metrics)
            if input_mode == "legacy_v4_physics_adapter":
                # Quarantine all synthetic reference-geometry calculations to None
                for key in _LEGACY_QUARANTINED_METRICS:
                    if key in exposed_metrics:
                        exposed_metrics[key] = None

            metrics.update(exposed_metrics)
            metrics.update(
                {
                    "burr_pct_of_gauge": result.metrics["burr_pct_of_thickness"],
                    "blade_clearance_pct": result.metrics["clearance_per_side_pct"],
                    "coil_edge_damage_detected": blanking_input.coil_edge_damage_detected,
                    "input_mode": input_mode,
                    "advisory_only": result.provenance.advisory_only,
                    "blanking_findings": [asdict(f) for f in result.findings],
                    "blanking_provenance": provenance_dict,
                    "confidence_policy": "schema_compatibility_default_only_calculator_is_deterministic",
                }
            )
            for finding in result.findings:
                recs.append(f"[{finding.severity}] ({finding.code}) {finding.message}")

            if input_mode == "legacy_v4_physics_adapter":
                summary = (
                    f"Tool/Die & Process physics ({line}, {status}, "
                    f"engine={result.provenance.module_version}, mode={input_mode}): "
                    f"clearance={result.metrics['clearance_per_side_pct']}%/side, "
                    f"burr={result.metrics['burr_pct_of_thickness']}%, "
                    f"coil_edge_damage={blanking_input.coil_edge_damage_detected}"
                )
            else:
                summary = (
                    f"Tool/Die & Process physics ({line}, {status}, "
                    f"engine={result.provenance.module_version}, mode={input_mode}): "
                    f"F_req={result.metrics['estimated_static_required_force_kn']} kN, "
                    f"clearance={result.metrics['clearance_per_side_pct']}%/side, "
                    f"burr={result.metrics['burr_pct_of_thickness']}%"
                )

            # Pass AgentFinding's schema default confidence unchanged (calculator is deterministic)
            return AgentFinding(
                agent_name=self.name,
                roles_represented=self.roles,
                skill_used=skill_used,
                status=status,
                summary=summary,
                metrics=metrics,
                recommendations=recs,
            )

        # Tandem line physics — delegated to authoritative `engineering/tandem.py`
        elif line == "tandem_line":
            try:
                tandem_input, input_mode, adapter_meta = map_scenario_to_tandem_input(scenario)
                profile = _build_tandem_profile(policy)
                result = evaluate_tandem(tandem_input, profile=profile)
            except (TypeError, ValueError) as exc:
                metrics.update(
                    {
                        "advisory_only": True,
                        "validation_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_validation_failure",
                    }
                )
                recs.append(
                    f"Invalid tandem engineering input or policy ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): invalid tandem input ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )
            except Exception as exc:
                metrics.update(
                    {
                        "advisory_only": True,
                        "unexpected_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_unexpected_exception",
                    }
                )
                recs.append(
                    f"Unexpected tandem evaluation error ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): unexpected tandem error ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )

            if input_mode == "legacy_v4_tandem_physics_adapter":
                allowed_codes = set(_LEGACY_TANDEM_ALLOWED_FINDING_CODES)
                exposed_findings = [f for f in result.findings if f.code in allowed_codes]
                suppressed_finding_codes = [f.code for f in result.findings if f.code not in allowed_codes]

                # Derive legacy tandem status solely from genuinely mapped legacy findings;
                # synthetic reference-geometry findings cannot alter agent status.
                legacy_tandem_status = "PASS"
                for finding in exposed_findings:
                    if finding.severity in _STATUS_SEVERITY:
                        legacy_tandem_status = _merge_status(legacy_tandem_status, finding.severity)
                status = _merge_status(status, legacy_tandem_status)

                adapter_meta = dict(adapter_meta)
                adapter_meta["suppressed_reference_finding_codes"] = suppressed_finding_codes
                adapter_meta["status_derivation"] = "computed_solely_from_mapped_legacy_findings"
            else:
                exposed_findings = list(result.findings)
                status = _merge_status(status, result.status)

            provenance_dict = asdict(result.provenance)
            provenance_dict["input_mode"] = input_mode
            if adapter_meta:
                provenance_dict["adapter_metadata"] = adapter_meta

            exposed_metrics = dict(result.metrics)
            if input_mode == "legacy_v4_tandem_physics_adapter":
                for key in _LEGACY_TANDEM_QUARANTINED_METRICS:
                    if key in exposed_metrics:
                        exposed_metrics[key] = None

            metrics.update(exposed_metrics)
            metrics.update(
                {
                    "double_blank_sensor_bypassed": tandem_input.double_blank_sensor_bypassed,
                    "part_in_die_sensor_fault": tandem_input.part_in_die_sensor_fault,
                    "transfer_interlock_fault": tandem_input.transfer_interlock_fault,
                    "class_a_cosmetic_defect": tandem_input.class_a_cosmetic_defect,
                    "input_mode": input_mode,
                    "advisory_only": result.provenance.advisory_only,
                    "tandem_findings": [asdict(f) for f in exposed_findings],
                    "tandem_provenance": provenance_dict,
                    "confidence_policy": "schema_compatibility_default_only_calculator_is_deterministic",
                }
            )
            for finding in exposed_findings:
                recs.append(f"[{finding.severity}] ({finding.code}) {finding.message}")

            if input_mode == "legacy_v4_tandem_physics_adapter":
                summary = (
                    f"Tool/Die & Process physics ({line}, {status}, "
                    f"engine={result.provenance.module_version}, mode={input_mode}): "
                    f"double_blank_bypass={tandem_input.double_blank_sensor_bypassed}, "
                    f"class_a_defect={tandem_input.class_a_cosmetic_defect}"
                )
            else:
                summary = (
                    f"Tool/Die & Process physics ({line}, {status}, "
                    f"engine={result.provenance.module_version}, mode={input_mode}): "
                    f"stations={result.metrics['station_count']}, "
                    f"max_load={result.metrics['max_station_load_utilization_pct']}%, "
                    f"min_xfer_margin={result.metrics['min_transfer_margin_s']} s, "
                    f"oee={result.metrics['oee_pct']}%"
                )

            return AgentFinding(
                agent_name=self.name,
                roles_represented=self.roles,
                skill_used=skill_used,
                status=status,
                summary=summary,
                metrics=metrics,
                recommendations=recs,
            )

        # Transfer & progressive line physics — delegated to authoritative `engineering/transfer.py`
        elif line == "transfer_progressive_line":
            try:
                transfer_input, input_mode, adapter_meta = map_scenario_to_transfer_input(scenario)
                profile = _build_transfer_profile(policy)
                result = evaluate_transfer(transfer_input, profile=profile)
            except (TypeError, ValueError) as exc:
                metrics.update(
                    {
                        "advisory_only": True,
                        "validation_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_validation_failure",
                    }
                )
                recs.append(
                    f"Invalid transfer engineering input or policy ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): invalid transfer input ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )
            except Exception as exc:
                metrics.update(
                    {
                        "advisory_only": True,
                        "unexpected_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_unexpected_exception",
                    }
                )
                recs.append(
                    f"Unexpected transfer evaluation error ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): unexpected transfer error ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )

            if input_mode == "legacy_v4_transfer_physics_adapter":
                allowed_codes = set(_LEGACY_TRANSFER_ALLOWED_FINDING_CODES)
                exposed_findings = [f for f in result.findings if f.code in allowed_codes]
                suppressed_finding_codes = [f.code for f in result.findings if f.code not in allowed_codes]

                # Derive legacy transfer status solely from genuinely mapped legacy findings;
                # synthetic reference-geometry findings cannot alter agent status.
                legacy_transfer_status = "PASS"
                for finding in exposed_findings:
                    if finding.severity in _STATUS_SEVERITY:
                        legacy_transfer_status = _merge_status(legacy_transfer_status, finding.severity)
                status = _merge_status(status, legacy_transfer_status)

                adapter_meta = dict(adapter_meta)
                adapter_meta["suppressed_reference_finding_codes"] = suppressed_finding_codes
                adapter_meta["status_derivation"] = "computed_solely_from_mapped_legacy_findings"
            else:
                exposed_findings = list(result.findings)
                status = _merge_status(status, result.status)

            provenance_dict = asdict(result.provenance)
            provenance_dict["input_mode"] = input_mode
            if adapter_meta:
                provenance_dict["adapter_metadata"] = adapter_meta

            exposed_metrics = dict(result.metrics)
            if input_mode == "legacy_v4_transfer_physics_adapter":
                for key in _LEGACY_TRANSFER_QUARANTINED_METRICS:
                    if key in exposed_metrics:
                        exposed_metrics[key] = None

            metrics.update(exposed_metrics)
            metrics.update(
                {
                    "crank_angle_interlock_verified": transfer_input.crank_angle_interlock_verified,
                    "fld_margin_pct": transfer_input.fld_safety_margin_pct,
                    "input_mode": input_mode,
                    "advisory_only": result.provenance.advisory_only,
                    "transfer_findings": [asdict(f) for f in exposed_findings],
                    "transfer_provenance": provenance_dict,
                    "confidence_policy": "schema_compatibility_default_only_calculator_is_deterministic",
                }
            )
            for finding in exposed_findings:
                recs.append(f"[{finding.severity}] ({finding.code}) {finding.message}")

            if input_mode == "legacy_v4_transfer_physics_adapter":
                summary = (
                    f"Tool/Die & Process physics ({line}, {status}, "
                    f"engine={result.provenance.module_version}, mode={input_mode}): "
                    f"crank_interlock={transfer_input.crank_angle_interlock_verified}, "
                    f"fld_margin={transfer_input.fld_safety_margin_pct}%"
                )
            else:
                summary = (
                    f"Tool/Die & Process physics ({line}, {status}, "
                    f"engine={result.provenance.module_version}, mode={input_mode}): "
                    f"stations={result.metrics['station_count']}, "
                    f"press_load={result.metrics['press_load_utilization_pct']}%, "
                    f"crank_margin={result.metrics['crank_angle_margin_deg']} deg, "
                    f"oee={result.metrics['oee_pct']}%"
                )

            return AgentFinding(
                agent_name=self.name,
                roles_represented=self.roles,
                skill_used=skill_used,
                status=status,
                summary=summary,
                metrics=metrics,
                recommendations=recs,
            )

        # Hot stamping + post-processing 3D laser physics — delegated to authoritative `engineering/hot_stamping.py`
        elif line == "hot_stamping_laser_line":
            try:
                hs_input, input_mode, adapter_meta = map_scenario_to_hot_stamping_input(scenario)
                profile = _build_hot_stamping_profile(policy)
                result = evaluate_hot_stamping(hs_input, profile=profile)
            except (TypeError, ValueError) as exc:
                metrics.update(
                    {
                        "advisory_only": True,
                        "validation_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_validation_failure",
                    }
                )
                recs.append(
                    f"Invalid hot-stamping engineering input or policy ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): invalid hot-stamping input ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )
            except Exception as exc:
                metrics.update(
                    {
                        "advisory_only": True,
                        "unexpected_error": str(exc),
                        "error_type": type(exc).__name__,
                        "confidence_policy": "zero_on_unexpected_exception",
                    }
                )
                recs.append(
                    f"Unexpected hot-stamping evaluation error ({type(exc).__name__}): {exc}. "
                    "Calculation aborted; human engineering verification required."
                )
                summary = f"Tool/Die & Process physics ({line}, CRITICAL_BLOCK): unexpected hot-stamping error ({type(exc).__name__})"
                return AgentFinding(
                    agent_name=self.name,
                    roles_represented=self.roles,
                    skill_used=skill_used,
                    status="CRITICAL_BLOCK",
                    summary=summary,
                    metrics=metrics,
                    recommendations=recs,
                    confidence=0.0,
                )

            if input_mode == "legacy_v4_hot_stamping_physics_adapter":
                allowed_codes = set(_LEGACY_HOT_STAMPING_ALLOWED_FINDING_CODES)
                exposed_findings = [f for f in result.findings if f.code in allowed_codes]
                suppressed_finding_codes = [f.code for f in result.findings if f.code not in allowed_codes]

                legacy_hs_status = "PASS"
                for finding in exposed_findings:
                    if finding.severity in _STATUS_SEVERITY:
                        legacy_hs_status = _merge_status(legacy_hs_status, finding.severity)
                status = _merge_status(status, legacy_hs_status)

                adapter_meta = dict(adapter_meta)
                adapter_meta["suppressed_reference_finding_codes"] = suppressed_finding_codes
                adapter_meta["status_derivation"] = "computed_solely_from_mapped_legacy_findings"
            else:
                exposed_findings = list(result.findings)
                status = _merge_status(status, result.status)

            provenance_dict = asdict(result.provenance)
            provenance_dict["input_mode"] = input_mode
            if adapter_meta:
                provenance_dict["adapter_metadata"] = adapter_meta

            exposed_metrics = dict(result.metrics)
            if input_mode == "legacy_v4_hot_stamping_physics_adapter":
                for key in _LEGACY_HOT_STAMPING_QUARANTINED_METRICS:
                    if key in exposed_metrics:
                        exposed_metrics[key] = None

            metrics.update(exposed_metrics)
            metrics.update(
                {
                    "furnace_temp_c": hs_input.furnace_temp_c,
                    "transfer_time_s": hs_input.transfer_time_s,
                    "quench_rate_c_per_s": hs_input.quench_rate_c_per_s,
                    "laser_haz_microcrack_um": hs_input.laser_haz_microcrack_um,
                    "input_mode": input_mode,
                    "advisory_only": result.provenance.advisory_only,
                    "hot_stamping_findings": [asdict(f) for f in exposed_findings],
                    "hot_stamping_provenance": provenance_dict,
                    "confidence_policy": "schema_compatibility_default_only_calculator_is_deterministic",
                }
            )
            for finding in exposed_findings:
                recs.append(f"[{finding.severity}] ({finding.code}) {finding.message}")

            summary = (
                f"Tool/Die & Process physics ({line}, {status}, "
                f"engine={result.provenance.module_version}, mode={input_mode}): "
                f"furnace={hs_input.furnace_temp_c} C, transfer={hs_input.transfer_time_s} s, "
                f"quench={hs_input.quench_rate_c_per_s} C/s, haz={hs_input.laser_haz_microcrack_um} um"
            )

            return AgentFinding(
                agent_name=self.name,
                roles_represented=self.roles,
                skill_used=skill_used,
                status=status,
                summary=summary,
                metrics=metrics,
                recommendations=recs,
            )

        summary = f"Tool/Die & Process physics ({line}, {status}): {metrics}"
        return AgentFinding(self.name, self.roles, skill_used, status, summary, metrics, recs, round(max(0.5, conf), 3))
