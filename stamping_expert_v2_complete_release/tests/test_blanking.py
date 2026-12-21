"""Stage 3A Verification Suite: Blanking Engineering Module (Normal, Abnormal, Boundary, Invalid Inputs)."""

import math
import unittest

from engineering.blanking import (
    BlankingInput,
    default_blanking_profile,
    evaluate_blanking,
)


class TestBlankingModule(unittest.TestCase):
    def _mild_steel_normal(self, **overrides) -> BlankingInput:
        base = dict(
            material_family="mild_steel",
            sheet_thickness_mm=1.2,
            cut_perimeter_mm=1200.0,
            ultimate_tensile_mpa=320.0,
            shear_strength_mpa=None,
            clearance_value_mm=0.096,
            clearance_basis="per_side",
            measured_burr_height_mm=0.036,
            blank_camber_mm=0.6,
            camber_span_mm=1000.0,
            nominal_feed_pitch_mm=400.0,
            actual_feed_pitch_mm=400.08,
            coil_width_mm=600.0,
            blank_area_mm2=187200.0,
            blanks_per_pitch=1,
            press_rated_capacity_kn=1000.0,
            stripping_factor=0.10,
            safety_factor=1.25,
            coil_edge_damage_detected=False,
        )
        base.update(overrides)
        return BlankingInput(**base)

    def test_01_normal_case_1_mild_steel_hand_verified(self) -> None:
        res = evaluate_blanking(self._mild_steel_normal())
        self.assertEqual(res.status, "PASS")
        self.assertEqual(len(res.findings), 0)
        m = res.metrics
        self.assertAlmostEqual(m["clearance_per_side_mm"], 0.0960, places=4)
        self.assertAlmostEqual(m["clearance_total_diametral_mm"], 0.1920, places=4)
        self.assertAlmostEqual(m["clearance_per_side_pct"], 8.00, places=2)
        self.assertAlmostEqual(m["clearance_total_diametral_pct"], 16.00, places=2)
        self.assertAlmostEqual(m["effective_shear_strength_mpa"], 256.00, places=2)
        self.assertAlmostEqual(m["estimated_static_cutting_force_kn"], 368.640, places=3)
        self.assertAlmostEqual(m["estimated_static_cutting_force_metric_tf"], 37.591, places=3)
        self.assertAlmostEqual(m["estimated_static_cutting_force_us_stf"], 41.437, places=3)
        self.assertAlmostEqual(m["estimated_static_stripping_force_kn"], 36.864, places=3)
        self.assertAlmostEqual(m["estimated_static_required_force_kn"], 506.880, places=3)
        self.assertAlmostEqual(m["estimated_static_required_force_metric_tf"], 51.687, places=3)
        self.assertAlmostEqual(m["estimated_static_required_force_us_stf"], 56.976, places=3)
        self.assertAlmostEqual(m["estimated_static_press_utilization_pct"], 50.69, places=2)
        self.assertAlmostEqual(m["burr_pct_of_thickness"], 3.00, places=2)
        self.assertAlmostEqual(m["camber_mm_per_m"], 0.600, places=3)
        self.assertAlmostEqual(m["feed_pitch_error_abs_mm"], 0.080, places=4)
        self.assertAlmostEqual(m["feed_pitch_error_rel_pct"], 0.0200, places=4)
        self.assertAlmostEqual(m["material_utilization_pct"], 78.00, places=2)
        self.assertEqual(res.provenance.details["shear_strength_source"], "estimated_from_uts")
        self.assertEqual(res.provenance.details["force_basis"], "estimated_static_flat_punch_not_verified_dynamic_peak")
        self.assertTrue(res.provenance.advisory_only)

    def test_02_normal_case_2_ahss_dp980_measured_tau_total_diametral_two_out(self) -> None:
        inp = BlankingInput(
            material_family="ahss_dp_cp",
            sheet_thickness_mm=1.6,
            cut_perimeter_mm=1500.0,
            ultimate_tensile_mpa=980.0,
            shear_strength_mpa=760.0,
            clearance_value_mm=0.400,
            clearance_basis="total_diametral",
            measured_burr_height_mm=0.056,
            blank_camber_mm=0.9,
            camber_span_mm=1000.0,
            nominal_feed_pitch_mm=500.0,
            actual_feed_pitch_mm=499.90,
            coil_width_mm=900.0,
            blank_area_mm2=171000.0,
            blanks_per_pitch=2,
            press_rated_capacity_kn=4000.0,
            stripping_factor=0.12,
            safety_factor=1.25,
            coil_edge_damage_detected=False,
        )
        res = evaluate_blanking(inp)
        self.assertEqual(res.status, "PASS")
        self.assertEqual([f.code for f in res.findings], ["high_strength_material_review"])
        self.assertEqual(res.findings[0].severity, "INFO")
        m = res.metrics
        self.assertAlmostEqual(m["clearance_per_side_mm"], 0.2000, places=4)
        self.assertAlmostEqual(m["clearance_per_side_pct"], 12.50, places=2)
        self.assertAlmostEqual(m["clearance_total_diametral_pct"], 25.00, places=2)
        self.assertAlmostEqual(m["effective_shear_strength_mpa"], 760.00, places=2)
        self.assertAlmostEqual(m["estimated_static_cutting_force_kn"], 1824.000, places=3)
        self.assertAlmostEqual(m["estimated_static_cutting_force_metric_tf"], 185.996, places=3)
        self.assertAlmostEqual(m["estimated_static_cutting_force_us_stf"], 205.026, places=3)
        self.assertAlmostEqual(m["estimated_static_stripping_force_kn"], 218.880, places=3)
        self.assertAlmostEqual(m["estimated_static_required_force_kn"], 2553.600, places=3)
        self.assertAlmostEqual(m["estimated_static_required_force_metric_tf"], 260.395, places=3)
        self.assertAlmostEqual(m["estimated_static_required_force_us_stf"], 287.036, places=3)
        self.assertAlmostEqual(m["estimated_static_press_utilization_pct"], 63.84, places=2)
        self.assertAlmostEqual(m["material_utilization_pct"], 76.00, places=2)
        self.assertEqual(res.provenance.details["shear_strength_source"], "measured")

    def test_03_abnormal_burr_over_clearance_and_coil_edge_damage(self) -> None:
        res = evaluate_blanking(
            self._mild_steel_normal(
                clearance_value_mm=0.168,  # 14% > 10%
                measured_burr_height_mm=0.0816,  # 6.8% > 5.0%
                coil_edge_damage_detected=True,
            )
        )
        self.assertEqual(res.status, "FAIL")
        codes = {f.code for f in res.findings}
        self.assertIn("blanking_over_clearance", codes)
        self.assertIn("blanking_excessive_burr", codes)
        self.assertIn("blanking_coil_edge_damage", codes)

    def test_04_abnormal_under_clearance_press_overload_and_low_utilization(self) -> None:
        res = evaluate_blanking(
            self._mild_steel_normal(
                clearance_value_mm=0.048,  # 4.0% < 6.0%
                press_rated_capacity_kn=550.0,  # 506.88 / 550 = 92.16% > 85%
                blank_area_mm2=150000.0,  # 62.5% < 70%
            )
        )
        self.assertEqual(res.status, "FAIL")
        codes = {f.code for f in res.findings}
        self.assertIn("blanking_under_clearance", codes)
        self.assertIn("blanking_static_press_utilization_exceeded", codes)
        self.assertIn("blanking_low_material_utilization", codes)

    def test_05_exact_inclusive_and_strict_boundary_checks(self) -> None:
        # Burr exactly 5.0% passes; 5.01% fails
        res_pass = evaluate_blanking(self._mild_steel_normal(measured_burr_height_mm=0.060))
        self.assertEqual(res_pass.status, "PASS")
        res_fail = evaluate_blanking(self._mild_steel_normal(measured_burr_height_mm=0.06012))
        self.assertEqual(res_fail.status, "FAIL")

        # Clearance exactly at 6.0% and 10.0% passes
        self.assertEqual(evaluate_blanking(self._mild_steel_normal(clearance_value_mm=0.072)).status, "PASS")
        self.assertEqual(evaluate_blanking(self._mild_steel_normal(clearance_value_mm=0.120)).status, "PASS")

        # Utilization exactly 70.0% passes; 69.99% warns; 100.0% valid
        self.assertEqual(evaluate_blanking(self._mild_steel_normal(blank_area_mm2=168000.0)).status, "PASS")
        self.assertEqual(evaluate_blanking(self._mild_steel_normal(blank_area_mm2=167976.0)).status, "WARN")
        self.assertEqual(evaluate_blanking(self._mild_steel_normal(blank_area_mm2=240000.0)).status, "PASS")

    def test_06_strict_type_bool_and_finiteness_rejections(self) -> None:
        # Booleans rejected for numeric parameters and blanks_per_pitch
        with self.assertRaises(TypeError):
            evaluate_blanking(self._mild_steel_normal(sheet_thickness_mm=True))
        with self.assertRaises(TypeError):
            evaluate_blanking(self._mild_steel_normal(blanks_per_pitch=True))
        with self.assertRaises(TypeError):
            evaluate_blanking(self._mild_steel_normal(shear_strength_mpa=False))
        with self.assertRaises(TypeError):
            evaluate_blanking(self._mild_steel_normal(press_rated_capacity_kn=True))

        # Non-bool rejected for coil_edge_damage_detected
        with self.assertRaises(TypeError):
            evaluate_blanking(self._mild_steel_normal(coil_edge_damage_detected=1))
        with self.assertRaises(TypeError):
            evaluate_blanking(self._mild_steel_normal(coil_edge_damage_detected="no"))

        # Non-finite values rejected (including optional numeric fields)
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(sheet_thickness_mm=math.nan))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(shear_strength_mpa=math.inf))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(shear_ratio_k=math.nan))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(press_rated_capacity_kn=math.inf))

    def test_07_domain_and_physical_impossibility_rejections(self) -> None:
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(material_family="titanium"))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(clearance_basis="radial"))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(clearance_value_mm=1.2, clearance_basis="per_side"))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(measured_burr_height_mm=-0.01))
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(blank_area_mm2=240001.0))  # > 100% util
        with self.assertRaises(ValueError):
            evaluate_blanking(self._mild_steel_normal(blanks_per_pitch=0))

    def test_08_default_profile_provenance_integrity(self) -> None:
        prof = default_blanking_profile()
        self.assertEqual(prof.profile_version, "blanking-v5.0-illustrative")
        for spec in prof.clearance_windows_per_side_pct.values():
            self.assertEqual(spec.validation_status, "illustrative_default")


if __name__ == "__main__":
    unittest.main()
