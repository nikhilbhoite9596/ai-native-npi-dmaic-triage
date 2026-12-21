"""Standalone Stage 3D Hot Stamping (PHS) & 3D Laser Engineering Example."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from engineering.hot_stamping import HotStampingInput, evaluate_hot_stamping


def main() -> None:
    normal = HotStampingInput(
        material_grade="22mnb5_alsi",
        sheet_thickness_mm=1.5,
        furnace_temp_c=930.0,
        transfer_time_s=5.5,
        quench_rate_c_per_s=38.0,
        laser_haz_microcrack_um=22.0,
        ideal_spm=3.0,
        availability_ratio=0.90,
        quality_ratio=0.98,
        furnace_soak_time_s=240.0,
        furnace_dew_point_c=-2.0,
        blank_entry_temp_c=820.0,
        part_extraction_temp_c=165.0,
        chiller_delta_t_c=5.2,
        press_rated_capacity_kn=12000.0,
        measured_press_load_kn=9000.0,
        measured_hardness_hrc=49.5,
        laser_assist_gas_bar=15.0,
        actual_gross_jph_running=168.0,
    )
    res_ok = evaluate_hot_stamping(normal)
    print("=== 1. Normal 22MnB5 AlSi Hot Stamping + 3D Laser ===")
    print(f"Status     : {res_ok.status} (advisory_only={res_ok.provenance.advisory_only})")
    print(
        f"Metallurgy : Furnace={res_ok.metrics['furnace_temp_c']} C | "
        f"Transfer={res_ok.metrics['transfer_time_s']} s | "
        f"Quench={res_ok.metrics['quench_rate_c_per_s']} C/s | "
        f"Hardness={res_ok.metrics['measured_hardness_hrc']} HRC"
    )
    print(
        f"Laser/OEE  : HAZ={res_ok.metrics['laser_haz_microcrack_um']} um | "
        f"OEE={res_ok.metrics['oee_pct']}% | Coverage={res_ok.metrics['assessment_coverage']['assessment_coverage_pct']}%"
    )

    crit = HotStampingInput(
        material_grade="22mnb5_alsi",
        sheet_thickness_mm=1.5,
        furnace_temp_c=932.0,
        transfer_time_s=8.4,
        quench_rate_c_per_s=21.0,
        laser_haz_microcrack_um=68.0,
        ideal_spm=3.0,
        availability_ratio=0.88,
        quality_ratio=0.91,
        measured_hardness_hrc=41.5,
    )
    res_crit = evaluate_hot_stamping(crit)
    print("\n=== 2. Critical Block (Transfer Delay, Quench Loss, Martensite Drop, HAZ Crack) ===")
    print(f"Status     : {res_crit.status} (advisory_only={res_crit.provenance.advisory_only})")
    for f in res_crit.findings:
        print(f"  * [{f.severity}] ({f.code}) {f.message}")


if __name__ == "__main__":
    main()
