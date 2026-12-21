#!/usr/bin/env python3
"""Standalone runnable example for Stage 3A Blanking Engineering Module."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from engineering.blanking import BlankingInput, evaluate_blanking


def main() -> None:
    examples = [
        (
            "Normal Case 1 — Mild Steel (CR4/DC04), Estimated Shear Strength, 1-out",
            BlankingInput(
                material_family="mild_steel",
                sheet_thickness_mm=1.2,
                cut_perimeter_mm=1200.0,
                ultimate_tensile_mpa=320.0,
                clearance_value_mm=0.096,
                clearance_basis="per_side",
                measured_burr_height_mm=0.036,
                blank_camber_mm=0.6,
                nominal_feed_pitch_mm=400.0,
                actual_feed_pitch_mm=400.08,
                coil_width_mm=600.0,
                blank_area_mm2=187200.0,
                blanks_per_pitch=1,
                press_rated_capacity_kn=1000.0,
                coil_edge_damage_detected=False,
            ),
        ),
        (
            "Normal Case 2 — AHSS DP980, Measured Shear Strength, Total Diametral, 2-out",
            BlankingInput(
                material_family="ahss_dp_cp",
                sheet_thickness_mm=1.6,
                cut_perimeter_mm=1500.0,
                ultimate_tensile_mpa=980.0,
                shear_strength_mpa=760.0,
                clearance_value_mm=0.400,
                clearance_basis="total_diametral",
                measured_burr_height_mm=0.056,
                blank_camber_mm=0.9,
                nominal_feed_pitch_mm=500.0,
                actual_feed_pitch_mm=499.90,
                coil_width_mm=900.0,
                blank_area_mm2=171000.0,
                blanks_per_pitch=2,
                press_rated_capacity_kn=4000.0,
                stripping_factor=0.12,
                coil_edge_damage_detected=False,
            ),
        ),
    ]

    for title, inp in examples:
        res = evaluate_blanking(inp)
        print(f"=== {title} ===")
        print(f"Status: {res.status} | Advisory Only: {res.provenance.advisory_only}")
        print(
            f"Clearance: {res.metrics['clearance_per_side_mm']} mm/side ({res.metrics['clearance_per_side_pct']}%) | "
            f"Total: {res.metrics['clearance_total_diametral_mm']} mm ({res.metrics['clearance_total_diametral_pct']}%)"
        )
        print(
            f"Static Force (Cut / Strip / Req): "
            f"{res.metrics['estimated_static_cutting_force_kn']} / "
            f"{res.metrics['estimated_static_stripping_force_kn']} / "
            f"{res.metrics['estimated_static_required_force_kn']} kN "
            f"({res.metrics['estimated_static_required_force_metric_tf']} metric tf, "
            f"{res.metrics['estimated_static_press_utilization_pct']}% press util)"
        )
        print(
            f"Quality & Nesting: Burr={res.metrics['burr_pct_of_thickness']}% | "
            f"Camber={res.metrics['camber_mm_per_m']} mm/m | "
            f"Feed Err={res.metrics['feed_pitch_error_abs_mm']} mm ({res.metrics['feed_pitch_error_rel_pct']}%) | "
            f"Util={res.metrics['material_utilization_pct']}%"
        )
        if res.findings:
            print("Findings:", json.dumps([f.__dict__ for f in res.findings], indent=2))
        print()


if __name__ == "__main__":
    main()
