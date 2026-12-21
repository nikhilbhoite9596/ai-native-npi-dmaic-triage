#!/usr/bin/env python3
"""Standalone runnable example for Stage 3B: engineering/tandem.py."""

from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engineering.tandem import InterPressTransferInput, TandemInput, TandemStationInput, evaluate_tandem


def build_door_outer_line() -> TandemInput:
    return TandemInput(
        material_family="mild_steel",
        sheet_thickness_mm=0.75,
        ultimate_tensile_mpa=340.0,
        stations=(
            TandemStationInput("OP10_DRAW", "draw", 20000.0, 12400.0, (3150.0, 3080.0, 3120.0, 3050.0), 4.20, 450.0, 225.0),
            TandemStationInput("OP20_TRIM", "trim_pierce", 10000.0, 5800.0, (1470.0, 1440.0, 1460.0, 1430.0), 4.00, 200.0, 80.0),
            TandemStationInput("OP30_FLANGE", "flange", 10000.0, 5200.0, (1320.0, 1290.0, 1310.0, 1280.0), 4.05, 200.0, 72.0),
            TandemStationInput("OP40_PIERCE", "cam_pierce", 8000.0, 3600.0, (910.0, 890.0, 905.0, 895.0), 3.95, 160.0, 48.0),
        ),
        transfers=(
            InterPressTransferInput("OP10_DRAW", "OP20_TRIM", 2.10, 2.60, 0.4, 0.3, 0.25, 0, 1),
            InterPressTransferInput("OP20_TRIM", "OP30_FLANGE", 2.05, 2.55, 0.3, 0.4, 0.20, 0, 1),
            InterPressTransferInput("OP30_FLANGE", "OP40_PIERCE", 2.00, 2.50, 0.2, 0.2, 0.15, 0, 1),
        ),
        cushion_force_kn=2400.0,
        binder_contact_area_mm2=600000.0,
        cushion_zone_forces_kn=(605.0, 595.0, 610.0, 590.0),
        cushion_zone_rated_kn=(800.0, 800.0, 800.0, 800.0),
        binder_blueing_pct=90.0,
        measured_thinning_pct=14.0,
        fld_safety_margin_pct=24.0,
        draw_in_asymmetry_mm=1.2,
        measured_springback_deg=0.8,
        flange_deviation_mm=0.22,
        dimensional_cpk=1.60,
        double_blank_sensor_bypassed=False,
        availability_ratio=0.92,
        quality_ratio=0.99,
        actual_gross_jph_running=800.0,
    )


def print_result(title: str, inp: TandemInput) -> None:
    res = evaluate_tandem(inp)
    m = res.metrics
    cov = m["assessment_coverage"]
    print(f"=== {title} ===")
    print(f"Status          : {res.status} (advisory_only={res.provenance.advisory_only})")
    print(f"Provenance      : {res.provenance.module_version} | profile={res.provenance.threshold_profile_version}")
    print(
        f"Production      : Bottleneck={m['bottleneck_station_id']} ({m['bottleneck_cycle_time_s']} s) | "
        f"Balance={m['line_balance_efficiency_pct']}% | Ideal={m['ideal_jph']} JPH | "
        f"GrossPlanned={m['actual_gross_jph_planned']} JPH | GoodPlanned={m['actual_good_jph_planned']} JPH | OEE={m['oee_pct']}%"
    )
    print(
        f"Cushion & Xfer  : p_b={m['nominal_binder_pressure_mpa']} MPa | "
        f"Draw={m['primary_draw_station_id']} (R_cushion={m['cushion_to_draw_force_ratio_pct']}%) | "
        f"Min xfer margin={m['min_transfer_margin_s']} s"
    )
    print(
        f"Coverage        : {cov['assessment_coverage_pct']}% "
        f"(assessed={len(cov['assessed_parameters'])}, not_assessed={len(cov['not_assessed_parameters'])})"
    )
    for st in m["stations"]:
        print(
            f"  - {st['station_id']:12s} [{st['operation_type']:11s}] {st['status']:14s} | "
            f"Load={st['load_utilization_pct']:6.2f}% ({st['measured_peak_load_metric_tf']} tf) | "
            f"Energy={st['energy_utilization_pct']}% | CornerImb={st['corner_imbalance_pct']}% | codes={st['finding_codes']}"
        )
    if res.findings:
        print("Findings        :")
        for f in res.findings:
            print(f"  * [{f.severity}] ({f.code}) {f.message}")
    print()


def main() -> None:
    normal = build_door_outer_line()
    print_result("1. Normal 4-Press Class-A Outer Door Tandem Line (100% Coverage)", normal)

    critical = replace(
        normal,
        double_blank_sensor_bypassed=True,
        class_a_cosmetic_defect="skid_line_and_slug_pimple",
        transfers=(replace(normal.transfers[0], transfer_time_s=2.70, available_window_s=2.60),) + normal.transfers[1:],
    )
    print_result("2. Critical Block (Double-Blank Bypass + Negative Transfer Margin + Class-A Defect)", critical)


if __name__ == "__main__":
    main()
