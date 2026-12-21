"""Standalone unit tests for Stage 3D Hot Stamping (PHS) & 3D Laser engineering module."""

import unittest
from dataclasses import replace

from engineering.hot_stamping import (
    HotStampingInput,
    default_hot_stamping_profile,
    evaluate_hot_stamping,
)


def _normal_phs_input(**overrides) -> HotStampingInput:
    base = dict(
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
    base.update(overrides)
    return HotStampingInput(**base)


class TestHotStampingModule(unittest.TestCase):
    def test_01_normal_case_1_22mnb5_alsi_hand_verified(self) -> None:
        res = evaluate_hot_stamping(_normal_phs_input())
        self.assertEqual(res.status, "PASS")
        self.assertEqual(res.findings, [])
        self.assertTrue(res.provenance.advisory_only)
        m = res.metrics
        self.assertAlmostEqual(m["transfer_time_margin_s"], 1.5, places=3)
        self.assertAlmostEqual(m["quench_rate_margin_c_per_s"], 11.0, places=2)
        self.assertAlmostEqual(m["press_load_utilization_pct"], 75.0, places=2)
        self.assertAlmostEqual(m["cycle_time_s"], 20.0, places=2)
        self.assertAlmostEqual(m["ideal_jph"], 180.0, places=1)
        self.assertAlmostEqual(m["performance_ratio"], 168.0 / 180.0, places=4)
        self.assertAlmostEqual(m["oee_pct"], 0.90 * (168.0 / 180.0) * 0.98 * 100.0, places=2)
        self.assertEqual(m["assessment_coverage"]["assessment_coverage_pct"], 100.0)

    def test_02_usibor_2000_preserves_pass_with_info_advisory(self) -> None:
        res = evaluate_hot_stamping(_normal_phs_input(material_grade="usibor_2000"))
        self.assertEqual(res.status, "PASS")
        self.assertEqual([f.code for f in res.findings], ["hot_stamp_uhss_2000_review"])
        self.assertEqual(res.findings[0].severity, "INFO")

    def test_03_all_three_safety_interlocks_trigger_critical_block(self) -> None:
        cases = [
            ("safety_plc_interlock_fault", "hot_stamp_safety_plc_interlock_fault"),
            ("chiller_flow_fault", "hot_stamp_chiller_flow_fault"),
            ("laser_enclosure_interlock_fault", "hot_stamp_laser_enclosure_interlock_fault"),
        ]
        for field, code in cases:
            res = evaluate_hot_stamping(_normal_phs_input(**{field: True}))
            self.assertEqual(res.status, "CRITICAL_BLOCK")
            self.assertIn(code, [f.code for f in res.findings])

    def test_04_martensite_transfer_quench_and_hardness_critical_blocks(self) -> None:
        r_xfer = evaluate_hot_stamping(_normal_phs_input(transfer_time_s=7.1))
        self.assertEqual(r_xfer.status, "CRITICAL_BLOCK")
        self.assertIn("hot_stamp_transfer_time_exceeded", [f.code for f in r_xfer.findings])

        r_quench = evaluate_hot_stamping(_normal_phs_input(quench_rate_c_per_s=26.9))
        self.assertEqual(r_quench.status, "CRITICAL_BLOCK")
        self.assertIn("hot_stamp_quench_rate_below_critical", [f.code for f in r_quench.findings])

        r_hrc = evaluate_hot_stamping(_normal_phs_input(measured_hardness_hrc=45.5))
        self.assertEqual(r_hrc.status, "CRITICAL_BLOCK")
        self.assertIn("hot_stamp_hardness_below_martensite_spec", [f.code for f in r_hrc.findings])

        # Exact inclusive boundaries pass
        r_bound = evaluate_hot_stamping(_normal_phs_input(transfer_time_s=7.0, quench_rate_c_per_s=27.0, measured_hardness_hrc=46.0))
        self.assertEqual(r_bound.status, "PASS")

    def test_05_furnace_chiller_extraction_and_laser_failures(self) -> None:
        res = evaluate_hot_stamping(
            _normal_phs_input(
                furnace_temp_c=895.0,
                furnace_soak_time_s=150.0,
                furnace_dew_point_c=7.5,
                blank_entry_temp_c=760.0,
                part_extraction_temp_c=225.0,
                chiller_delta_t_c=10.2,
                laser_haz_microcrack_um=68.0,
                laser_assist_gas_bar=9.5,
            )
        )
        self.assertEqual(res.status, "FAIL")
        codes = {f.code for f in res.findings}
        for expected in (
            "hot_stamp_furnace_temp_out_of_window",
            "hot_stamp_insufficient_soak_time",
            "hot_stamp_dew_point_out_of_window",
            "hot_stamp_low_blank_entry_temp",
            "hot_stamp_high_extraction_temp",
            "hot_stamp_chiller_delta_t_exceeded",
            "laser_haz_microcrack_exceeded",
            "laser_assist_gas_pressure_low",
        ):
            self.assertIn(expected, codes)

    def test_06_press_load_fail_and_critical_overload(self) -> None:
        r_fail = evaluate_hot_stamping(_normal_phs_input(measured_press_load_kn=10800.0))  # 90%
        self.assertEqual(r_fail.status, "FAIL")
        self.assertIn("hot_stamp_press_load_limit_exceeded", [f.code for f in r_fail.findings])

        r_crit = evaluate_hot_stamping(_normal_phs_input(measured_press_load_kn=12200.0))  # 101.67%
        self.assertEqual(r_crit.status, "CRITICAL_BLOCK")
        self.assertIn("hot_stamp_press_overload", [f.code for f in r_crit.findings])

    def test_07_production_oee_missing_low_and_above_ideal(self) -> None:
        r_miss = evaluate_hot_stamping(_normal_phs_input(actual_gross_jph_running=None))
        self.assertEqual(r_miss.status, "PASS")
        self.assertIsNone(r_miss.metrics["oee_pct"])
        self.assertEqual(r_miss.metrics["production_measurement_status"], "incomplete_missing_actual_gross_jph_running")

        r_low = evaluate_hot_stamping(_normal_phs_input(actual_gross_jph_running=120.0))  # OEE = 58.8%
        self.assertEqual(r_low.status, "WARN")
        self.assertIn("hot_stamp_low_oee", [f.code for f in r_low.findings])

        r_cap = evaluate_hot_stamping(_normal_phs_input(actual_gross_jph_running=195.0))
        self.assertEqual(r_cap.status, "WARN")
        self.assertEqual(r_cap.metrics["performance_ratio"], 1.0)
        self.assertIn("hot_stamp_actual_rate_exceeds_ideal_capacity", [f.code for f in r_cap.findings])

    def test_08_custom_profile_rejects_weakened_critical_limits(self) -> None:
        prof = default_hot_stamping_profile()
        bad_xfer = replace(prof, transfer_time_critical_max_s=replace(prof.transfer_time_critical_max_s, max_value=8.0))
        with self.assertRaises(ValueError):
            evaluate_hot_stamping(_normal_phs_input(), profile=bad_xfer)

        bad_quench = replace(prof, quench_rate_critical_min_c_per_s=replace(prof.quench_rate_critical_min_c_per_s, min_value=20.0))
        with self.assertRaises(ValueError):
            evaluate_hot_stamping(_normal_phs_input(), profile=bad_quench)

        bad_press = replace(prof, press_overload_critical_pct=105.0)
        with self.assertRaises(ValueError):
            evaluate_hot_stamping(_normal_phs_input(), profile=bad_press)

    def test_09_strict_input_validation(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_hot_stamping(_normal_phs_input(material_grade="unknown_grade"))
        with self.assertRaises(ValueError):
            evaluate_hot_stamping(_normal_phs_input(transfer_time_s=0.0))
        with self.assertRaises(ValueError):
            evaluate_hot_stamping(_normal_phs_input(press_rated_capacity_kn=12000.0, measured_press_load_kn=None))
        with self.assertRaises(TypeError):
            evaluate_hot_stamping(_normal_phs_input(safety_plc_interlock_fault="no"))  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            evaluate_hot_stamping(_normal_phs_input(furnace_temp_c=True))  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
