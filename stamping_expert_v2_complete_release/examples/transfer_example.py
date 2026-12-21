"""Standalone Stage 3C Example: Transfer Die Stamping Engineering Module (engineering/transfer.py)."""

from dataclasses import replace
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from engineering.transfer import TransferInput, TransferStationInput, evaluate_transfer


def _build_normal_transfer_case() -> TransferInput:
    stations = (
        TransferStationInput("S1_DRAW", "draw", 4500.0, -1000.0, 6000.0),
        TransferStationInput("S2_RESTRIKE", "restrike", 4000.0, -600.0, 5500.0),
        TransferStationInput("S3_TRIM", "trim", 3500.0, -200.0, 5000.0),
        TransferStationInput("S4_PIERCE", "pierce", 3500.0, 200.0, 5000.0),
        TransferStationInput("S5_FLANGE", "flange", 3800.0, 600.0, 5500.0),
        TransferStationInput("S6_CAM_PIERCE", "cam_pierce", 3700.0, 1000.0, 5000.0),
    )
    return TransferInput(
        material_family="mild_steel",
        sheet_thickness_mm=1.4,
        ultimate_tensile_mpa=340.0,
        press_rated_capacity_kn=30000.0,
        stations=stations,
        ideal_spm=20.0,
        available_crank_window_deg=200.0,
        required_transfer_angle_deg=176.0,
        crank_angle_interlock_verified=True,
        measured_thinning_pct=17.0,
        fld_safety_margin_pct=21.0,
        availability_ratio=0.92,
        quality_ratio=0.99,
        rated_eccentric_moment_knm=2500.0,
        rated_press_energy_kj=800.0,
        measured_press_energy_kj=480.0,
        nominal_transfer_pitch_mm=400.0,
        measured_transfer_pitch_mm=400.12,
        measured_springback_deg=0.9,
        flange_deviation_mm=0.22,
        dimensional_cpk=1.48,
        actual_gross_jph_running=1140.0,
    )


def main() -> None:
    normal = _build_normal_transfer_case()
    r1 = evaluate_transfer(normal)
    m1 = r1.metrics
    print("=== 1. Normal 6-Station Transfer Press (100% Coverage) ===")
    print(f"Status     : {r1.status} (advisory_only={r1.provenance.advisory_only})")
    print(f"Press Load : {m1['total_press_load_kn']} kN ({m1['press_load_utilization_pct']}%) | x_cop={m1['center_of_pressure_x_mm']} mm | M_x={m1['overturning_moment_x_knm']} kN*m ({m1['eccentric_moment_utilization_pct']}%)")
    print(f"Sync & OEE : CrankMargin={m1['crank_angle_margin_deg']} deg ({m1['crank_angle_margin_s']} s) | GoodPlanned={m1['actual_good_jph_planned']} JPH | OEE={m1['oee_pct']}%")

    crit = replace(
        normal,
        crank_angle_interlock_verified=False,
        available_crank_window_deg=170.0,
        required_transfer_angle_deg=176.0,
    )
    r2 = evaluate_transfer(crit)
    print("\n=== 2. Critical Block (Unverified Interlock + Negative Crank Margin) ===")
    print(f"Status     : {r2.status} (advisory_only={r2.provenance.advisory_only})")
    for f in r2.findings:
        print(f"  * [{f.severity}] ({f.code}) {f.message}")


if __name__ == "__main__":
    main()
