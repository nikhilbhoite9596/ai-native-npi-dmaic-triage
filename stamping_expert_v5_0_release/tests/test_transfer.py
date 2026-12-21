"""Standalone Unit Tests for Stage 3C Transfer Die Stamping Module (engineering/transfer.py)."""

from dataclasses import replace
import unittest

from engineering.transfer import (
    KN_PER_METRIC_TF,
    KN_PER_US_STF,
    TRANSFER_MODULE_VERSION,
    TransferInput,
    TransferStationInput,
    default_transfer_profile,
    evaluate_transfer,
)


def _normal_case_1_mild_steel() -> TransferInput:
    """Hand-verified 6-station mild steel cross-member transfer press (100% coverage)."""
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


class TestTransferModule(unittest.TestCase):
    def test_01_normal_case_1_mild_steel_hand_verified(self) -> None:
        res = evaluate_transfer(_normal_case_1_mild_steel())
        self.assertEqual(res.status, "PASS")
        self.assertTrue(res.provenance.advisory_only)
        self.assertEqual(res.provenance.module_version, TRANSFER_MODULE_VERSION)
        self.assertEqual(res.findings, [])

        m = res.metrics
        self.assertEqual(m["station_count"], 6)
        self.assertAlmostEqual(m["total_press_load_kn"], 23000.0, places=2)
        self.assertAlmostEqual(m["total_press_load_metric_tf"], round(23000.0 / KN_PER_METRIC_TF, 2), places=2)
        self.assertAlmostEqual(m["total_press_load_us_stf"], round(23000.0 / KN_PER_US_STF, 2), places=2)
        self.assertAlmostEqual(m["press_load_utilization_pct"], 76.67, places=2)
        self.assertAlmostEqual(m["center_of_pressure_x_mm"], -40.0, places=2)
        self.assertAlmostEqual(m["overturning_moment_x_knm"], 920.0, places=2)
        self.assertAlmostEqual(m["eccentric_moment_utilization_pct"], 36.80, places=2)
        self.assertAlmostEqual(m["press_energy_utilization_pct"], 60.0, places=2)
        self.assertAlmostEqual(m["cycle_time_s"], 3.000, places=3)
        self.assertAlmostEqual(m["crank_angle_margin_deg"], 24.0, places=2)
        self.assertAlmostEqual(m["crank_angle_margin_s"], 0.200, places=3)
        self.assertAlmostEqual(m["transfer_pitch_error_abs_mm"], 0.120, places=3)
        self.assertAlmostEqual(m["transfer_pitch_error_rel_pct"], 0.03, places=4)
        self.assertAlmostEqual(m["ideal_jph"], 1200.0, places=1)
        self.assertAlmostEqual(m["performance_ratio"], 0.9500, places=4)
        self.assertAlmostEqual(m["actual_gross_jph_planned"], 1048.8, places=1)
        self.assertAlmostEqual(m["actual_good_jph_planned"], 1038.3, places=1)
        self.assertAlmostEqual(m["oee_pct"], 86.53, places=2)
        self.assertEqual(m["assessment_coverage"]["assessment_coverage_pct"], 100.0)

    def test_02_high_strength_ahss_dp980_preserves_pass_with_info(self) -> None:
        dp980 = replace(
            _normal_case_1_mild_steel(),
            material_family="ahss_dp_cp",
            ultimate_tensile_mpa=980.0,
            measured_thinning_pct=13.0,
        )
        res = evaluate_transfer(dp980)
        self.assertEqual(res.status, "PASS")
        self.assertEqual([f.code for f in res.findings], ["high_strength_transfer_review"])
        self.assertEqual(res.findings[0].severity, "INFO")

    def test_03_all_four_safety_interlocks_trigger_critical_block(self) -> None:
        base = _normal_case_1_mild_steel()
        cases = [
            ({"crank_angle_interlock_verified": False}, "transfer_crank_angle_interlock_unverified"),
            ({"part_in_station_sensor_fault": True}, "transfer_part_in_station_sensor_fault"),
            ({"finger_clamp_fault": True}, "transfer_finger_clamp_fault"),
            ({"double_blank_detected": True}, "transfer_double_blank_detected"),
        ]
        for overrides, expected_code in cases:
            res = evaluate_transfer(replace(base, **overrides))
            self.assertEqual(res.status, "CRITICAL_BLOCK")
            self.assertIn(expected_code, [f.code for f in res.findings])

    def test_04_press_station_and_eccentric_moment_overload_boundaries(self) -> None:
        base = _normal_case_1_mild_steel()

        # Press overload > 100% -> CRITICAL_BLOCK
        res_p = evaluate_transfer(replace(base, press_rated_capacity_kn=22000.0))
        self.assertEqual(res_p.status, "CRITICAL_BLOCK")
        self.assertIn("transfer_press_overload", [f.code for f in res_p.findings])

        # Station overload > 100% -> CRITICAL_BLOCK + station finding_codes populated
        st0_ov = replace(base.stations[0], measured_load_kn=6200.0)
        res_s = evaluate_transfer(replace(base, stations=(st0_ov,) + base.stations[1:]))
        self.assertEqual(res_s.status, "CRITICAL_BLOCK")
        self.assertIn("transfer_station_overload", res_s.metrics["stations"][0]["finding_codes"])

        # Eccentric moment overload > 100% -> CRITICAL_BLOCK (920 kN*m > 900 kN*m rated)
        res_m = evaluate_transfer(replace(base, rated_eccentric_moment_knm=900.0))
        self.assertEqual(res_m.status, "CRITICAL_BLOCK")
        self.assertIn("transfer_eccentric_moment_overload", [f.code for f in res_m.findings])

    def test_05_crank_angle_margin_fail_and_negative_collision_critical_block(self) -> None:
        base = _normal_case_1_mild_steel()

        # Exact boundary 15.0 deg -> PASS
        res_15 = evaluate_transfer(replace(base, available_crank_window_deg=195.0, required_transfer_angle_deg=180.0))
        self.assertEqual(res_15.status, "PASS")

        # Low positive margin (10.0 deg < 15.0 deg) -> FAIL
        res_10 = evaluate_transfer(replace(base, available_crank_window_deg=190.0, required_transfer_angle_deg=180.0))
        self.assertEqual(res_10.status, "FAIL")
        self.assertIn("transfer_low_crank_angle_margin", [f.code for f in res_10.findings])

        # Negative margin (-5.0 deg) -> CRITICAL_BLOCK
        res_neg = evaluate_transfer(replace(base, available_crank_window_deg=175.0, required_transfer_angle_deg=180.0))
        self.assertEqual(res_neg.status, "CRITICAL_BLOCK")
        self.assertIn("transfer_crank_angle_collision_risk", [f.code for f in res_neg.findings])

    def test_06_zero_load_dry_cycle_prevents_division_by_zero(self) -> None:
        base = _normal_case_1_mild_steel()
        zero_stations = tuple(replace(st, measured_load_kn=0.0) for st in base.stations)
        res = evaluate_transfer(replace(base, stations=zero_stations))
        self.assertEqual(res.status, "PASS")
        self.assertEqual(res.metrics["total_press_load_kn"], 0.0)
        self.assertIsNone(res.metrics["center_of_pressure_x_mm"])
        self.assertEqual(res.metrics["overturning_moment_x_knm"], 0.0)
        self.assertIn("press:center_of_pressure_x", res.metrics["assessment_coverage"]["not_applicable_parameters"])

    def test_07_production_analytics_shortfall_missing_and_above_ideal(self) -> None:
        base = _normal_case_1_mild_steel()

        # Shortfall -> WARN low OEE
        res_low = evaluate_transfer(replace(base, actual_gross_jph_running=840.0))
        self.assertAlmostEqual(res_low.metrics["performance_ratio"], 0.70, places=4)
        self.assertAlmostEqual(res_low.metrics["oee_pct"], 63.76, places=2)
        self.assertEqual(res_low.status, "WARN")
        self.assertIn("transfer_low_oee", [f.code for f in res_low.findings])

        # Missing actual_gross_jph_running -> None & not_assessed
        res_none = evaluate_transfer(replace(base, actual_gross_jph_running=None))
        self.assertIsNone(res_none.metrics["performance_ratio"])
        self.assertIsNone(res_none.metrics["oee_pct"])
        self.assertIn("production:oee", res_none.metrics["assessment_coverage"]["not_assessed_parameters"])

        # Above ideal (1300 > 1200) -> P capped at 1.0 + WARN
        res_over = evaluate_transfer(replace(base, actual_gross_jph_running=1300.0))
        self.assertEqual(res_over.metrics["performance_ratio"], 1.0)
        self.assertEqual(res_over.status, "WARN")
        self.assertIn("transfer_actual_rate_exceeds_ideal_capacity", [f.code for f in res_over.findings])

    def test_08_forming_dimensional_and_pitch_failures(self) -> None:
        base = _normal_case_1_mild_steel()
        bad = replace(
            base,
            measured_transfer_pitch_mm=400.45,
            measured_thinning_pct=25.0,
            fld_safety_margin_pct=11.0,
            measured_springback_deg=2.6,
            flange_deviation_mm=0.70,
            dimensional_cpk=0.92,
        )
        res = evaluate_transfer(bad)
        self.assertEqual(res.status, "FAIL")
        codes = {f.code for f in res.findings}
        for exp in (
            "transfer_pitch_error_exceeded",
            "transfer_excessive_thinning",
            "transfer_low_fld_margin",
            "transfer_excessive_springback",
            "transfer_flange_deviation",
            "transfer_low_dimensional_cpk",
        ):
            self.assertIn(exp, codes)

    def test_09_custom_profile_validation_and_cpk_consistency(self) -> None:
        base = _normal_case_1_mild_steel()
        p = default_transfer_profile()

        # Weakening critical limits rejected
        with self.assertRaises(ValueError):
            evaluate_transfer(base, profile=replace(p, press_overload_critical_pct=110.0))
        with self.assertRaises(ValueError):
            evaluate_transfer(base, profile=replace(p, eccentric_moment_critical_pct=105.0))
        with self.assertRaises(ValueError):
            bad_ca = replace(p.crank_angle_margin_min_deg, min_value=-2.0)
            evaluate_transfer(base, profile=replace(p, crank_angle_margin_min_deg=bad_ca))

        # Inconsistent Cpk metadata rejected
        with self.assertRaises(ValueError):
            bad_cpk = replace(p.cpk_spec, min_value=0.90)
            evaluate_transfer(base, profile=replace(p, cpk_spec=bad_cpk))
        with self.assertRaises(ValueError):
            bad_cpk_w = replace(p.cpk_spec, warn_below=1.50)
            evaluate_transfer(base, profile=replace(p, cpk_spec=bad_cpk_w))

    def test_10_strict_input_validation(self) -> None:
        base = _normal_case_1_mild_steel()
        with self.assertRaises(TypeError):
            evaluate_transfer(replace(base, ideal_spm=True))
        with self.assertRaises(TypeError):
            evaluate_transfer(replace(base, crank_angle_interlock_verified="yes"))  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            evaluate_transfer(replace(base, available_crank_window_deg=365.0))
        with self.assertRaises(ValueError):
            evaluate_transfer(replace(base, rated_press_energy_kj=800.0, measured_press_energy_kj=None))
        with self.assertRaises(ValueError):
            evaluate_transfer(replace(base, nominal_transfer_pitch_mm=400.0, measured_transfer_pitch_mm=None))
        with self.assertRaises(ValueError):
            dup = replace(base.stations[1], station_id="S1_DRAW")
            evaluate_transfer(replace(base, stations=(base.stations[0], dup) + base.stations[2:]))


if __name__ == "__main__":
    unittest.main()
