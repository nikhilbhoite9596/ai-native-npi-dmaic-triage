"""Stage 3B Unit & Verification Tests for standalone engineering/tandem.py.

All expected numerical outputs are computed independently in the tests rather than
importing internal helpers from engineering/tandem.py.
"""

from dataclasses import replace
import unittest

from core.schemas import ThresholdSpec
from engineering.tandem import (
    TANDEM_MODULE_VERSION,
    TANDEM_PROFILE_VERSION,
    InterPressTransferInput,
    TandemInput,
    TandemStationInput,
    default_tandem_profile,
    evaluate_tandem,
)


def _normal_case_1_mild_steel() -> TandemInput:
    """4-press Class-A outer door tandem line (Mild Steel, 0.75 mm, UTS 340 MPa)."""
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


def _normal_case_2_ahss_dp780() -> TandemInput:
    """5-press AHSS DP780 structural body-side tandem line (1.4 mm, UTS 820 MPa)."""
    return TandemInput(
        material_family="ahss_dp_cp",
        sheet_thickness_mm=1.4,
        ultimate_tensile_mpa=820.0,
        stations=(
            TandemStationInput("OP10_DRAW", "draw", 25000.0, 18500.0, (4720.0, 4580.0, 4650.0, 4550.0), 5.00, 600.0, 390.0),
            TandemStationInput("OP20_TRIM", "trim_pierce", 12000.0, 8400.0, (2130.0, 2070.0, 2110.0, 2090.0), 4.60, 260.0, 130.0),
            TandemStationInput("OP30_RESTRIKE", "restrike", 12000.0, 9000.0, (2280.0, 2220.0, 2260.0, 2240.0), 4.80, 260.0, 143.0),
            TandemStationInput("OP40_FLANGE", "flange", 10000.0, 6500.0, (1650.0, 1600.0, 1630.0, 1620.0), 4.50, 220.0, 105.0),
            TandemStationInput("OP50_CAMPIERCE", "cam_pierce", 8000.0, 4800.0, (1220.0, 1180.0, 1210.0, 1190.0), 4.40, 180.0, 72.0),
        ),
        transfers=(
            InterPressTransferInput("OP10_DRAW", "OP20_TRIM", 2.40, 3.00, 0.5, 0.4, 0.3, 0, 1),
            InterPressTransferInput("OP20_TRIM", "OP30_RESTRIKE", 2.35, 2.90, 0.4, 0.4, 0.2, 0, 1),
            InterPressTransferInput("OP30_RESTRIKE", "OP40_FLANGE", 2.30, 2.85, 0.3, 0.5, 0.2, 0, 1),
            InterPressTransferInput("OP40_FLANGE", "OP50_CAMPIERCE", 2.25, 2.80, 0.3, 0.3, 0.2, 0, 1),
        ),
        cushion_force_kn=4500.0,
        binder_contact_area_mm2=750000.0,
        cushion_zone_forces_kn=(1140.0, 1110.0, 1135.0, 1115.0),
        measured_thinning_pct=14.5,
        fld_safety_margin_pct=19.0,
        measured_springback_deg=1.4,
        flange_deviation_mm=0.30,
        dimensional_cpk=1.45,
        double_blank_sensor_bypassed=False,
        availability_ratio=0.89,
        quality_ratio=0.985,
        actual_gross_jph_running=684.0,
    )


class TestTandemModule(unittest.TestCase):
    def test_01_normal_case_1_mild_steel_hand_verified(self) -> None:
        res = evaluate_tandem(_normal_case_1_mild_steel())
        self.assertEqual(res.status, "PASS")
        self.assertEqual(res.findings, [])

        m = res.metrics
        # Independent checks: T_bn = 4.20 s -> ideal_jph = 3600/4.20 = 857.142857
        # P = 800 / 857.142857 = 0.933333; OEE = 0.92 * 0.933333 * 0.99 * 100 = 85.008%
        # Gross planned = 800 * 0.92 = 736.0; Good planned = 736.0 * 0.99 = 728.64
        self.assertEqual(m["bottleneck_station_id"], "OP10_DRAW")
        self.assertAlmostEqual(m["line_balance_efficiency_pct"], 96.43, places=2)
        self.assertAlmostEqual(m["ideal_spm"], 14.29, places=2)
        self.assertAlmostEqual(m["ideal_jph"], 857.1, places=1)
        self.assertAlmostEqual(m["theoretical_good_jph_at_ideal_speed"], 780.7, places=1)
        self.assertAlmostEqual(m["actual_gross_jph_running"], 800.0, places=1)
        self.assertAlmostEqual(m["actual_gross_jph_planned"], 736.0, places=1)
        self.assertAlmostEqual(m["actual_good_jph_planned"], 728.6, places=1)
        self.assertAlmostEqual(m["performance_ratio"], 0.9333, places=4)
        self.assertAlmostEqual(m["oee_pct"], 85.01, places=2)
        self.assertEqual(m["production_measurement_status"], "measured_complete")
        self.assertAlmostEqual(m["nominal_binder_pressure_mpa"], 4.000, places=3)
        self.assertAlmostEqual(m["cushion_to_draw_force_ratio_pct"], 19.35, places=2)
        self.assertAlmostEqual(m["min_transfer_margin_s"], 0.500, places=3)

        op10 = m["stations"][0]
        self.assertEqual(op10["status"], "PASS")
        self.assertEqual(op10["finding_codes"], [])
        self.assertAlmostEqual(op10["load_utilization_pct"], 62.00, places=2)
        self.assertAlmostEqual(op10["measured_peak_load_metric_tf"], 1264.45, places=2)
        self.assertAlmostEqual(op10["measured_peak_load_us_stf"], 1393.82, places=2)

        # Buffer utilization must appear in assessed_parameters and transfer diagnostics
        self.assertIn("transfer:OP10_DRAW->OP20_TRIM:buffer_utilization", m["assessment_coverage"]["assessed_parameters"])
        self.assertEqual(m["transfers"][0]["finding_codes"], [])
        self.assertEqual(m["assessment_coverage"]["assessment_coverage_pct"], 100.0)
        self.assertEqual(res.provenance.module_version, TANDEM_MODULE_VERSION)
        self.assertEqual(res.provenance.threshold_profile_version, TANDEM_PROFILE_VERSION)
        self.assertTrue(res.provenance.advisory_only)

    def test_02_normal_case_2_ahss_dp780_pass_with_info_advisory(self) -> None:
        res = evaluate_tandem(_normal_case_2_ahss_dp780())
        self.assertEqual(res.status, "PASS")
        self.assertEqual([f.code for f in res.findings], ["high_strength_tandem_review"])

        # Ideal JPH = 720.0; actual running = 684.0 -> P = 0.95; OEE = 0.89 * 0.95 * 0.985 * 100 = 83.28%
        m = res.metrics
        self.assertAlmostEqual(m["ideal_jph"], 720.0, places=1)
        self.assertAlmostEqual(m["performance_ratio"], 0.95, places=4)
        self.assertAlmostEqual(m["actual_gross_jph_planned"], 608.8, places=1)
        self.assertAlmostEqual(m["actual_good_jph_planned"], 599.6, places=1)
        self.assertAlmostEqual(m["oee_pct"], 83.28, places=2)

    def test_03_production_analytics_shortfall_missing_actual_and_exceeding_ideal(self) -> None:
        base = _normal_case_1_mild_steel()

        # Case A: Actual JPH well below ideal capacity (600 vs 857.1) -> P=0.70, OEE=63.76% -> WARN
        res_low = evaluate_tandem(replace(base, actual_gross_jph_running=600.0))
        self.assertAlmostEqual(res_low.metrics["performance_ratio"], 0.70, places=4)
        self.assertAlmostEqual(res_low.metrics["actual_gross_jph_planned"], 552.0, places=1)
        self.assertAlmostEqual(res_low.metrics["actual_good_jph_planned"], 546.5, places=1)
        self.assertAlmostEqual(res_low.metrics["oee_pct"], 63.76, places=2)
        self.assertEqual(res_low.status, "WARN")
        self.assertIn("tandem_low_oee", [f.code for f in res_low.findings])

        # Case B: Missing actual production data -> performance & OEE None, marked not_assessed
        res_missing = evaluate_tandem(replace(base, actual_gross_jph_running=None))
        self.assertIsNone(res_missing.metrics["performance_ratio"])
        self.assertIsNone(res_missing.metrics["oee_pct"])
        self.assertIsNone(res_missing.metrics["actual_gross_jph_planned"])
        self.assertIsNone(res_missing.metrics["actual_good_jph_planned"])
        self.assertEqual(res_missing.metrics["production_measurement_status"], "incomplete_missing_actual_gross_jph_running")
        na = res_missing.metrics["assessment_coverage"]["not_assessed_parameters"]
        self.assertIn("production:performance_ratio", na)
        self.assertIn("production:oee", na)

        # Case C: Actual running JPH exceeds ideal capacity (950 > 857.1) -> capped at 1.0 + WARN finding
        res_over = evaluate_tandem(replace(base, actual_gross_jph_running=950.0))
        self.assertEqual(res_over.metrics["performance_ratio"], 1.0)
        self.assertEqual(res_over.status, "WARN")
        self.assertIn("tandem_actual_rate_exceeds_ideal_capacity", [f.code for f in res_over.findings])

    def test_04_missing_rated_energy_on_one_station_only(self) -> None:
        base = _normal_case_1_mild_steel()
        st1_no_energy = replace(base.stations[1], rated_energy_kj=None, measured_work_energy_kj=None)
        res = evaluate_tandem(replace(base, stations=(base.stations[0], st1_no_energy, base.stations[2], base.stations[3])))

        self.assertIsNone(res.metrics["stations"][1]["energy_utilization_pct"])
        self.assertIsNotNone(res.metrics["stations"][0]["energy_utilization_pct"])
        na = res.metrics["assessment_coverage"]["not_assessed_parameters"]
        self.assertEqual(na, ["station:OP20_TRIM:energy_utilization"])
        self.assertIn("station:OP10_DRAW:energy_utilization", res.metrics["assessment_coverage"]["assessed_parameters"])

    def test_05_zero_availability_and_zero_quality_valid_with_zero_output(self) -> None:
        base = _normal_case_1_mild_steel()
        res_a = evaluate_tandem(replace(base, availability_ratio=0.0))
        self.assertEqual(res_a.metrics["actual_gross_jph_planned"], 0.0)
        self.assertEqual(res_a.metrics["actual_good_jph_planned"], 0.0)
        self.assertEqual(res_a.metrics["oee_pct"], 0.0)
        self.assertEqual(res_a.status, "WARN")

        res_q = evaluate_tandem(replace(base, quality_ratio=0.0))
        self.assertAlmostEqual(res_q.metrics["actual_gross_jph_planned"], 736.0, places=1)
        self.assertEqual(res_q.metrics["actual_good_jph_planned"], 0.0)
        self.assertEqual(res_q.metrics["oee_pct"], 0.0)

    def test_06_zero_load_and_zero_peak_unbalanced_corners_both_reported(self) -> None:
        base = _normal_case_1_mild_steel()

        # Peak = 0, corners = (0,0,0,0) -> not_applicable, no division by zero
        st_idle = replace(base.stations[3], measured_peak_load_kn=0.0, corner_loads_kn=(0.0, 0.0, 0.0, 0.0))
        res_idle = evaluate_tandem(replace(base, stations=base.stations[:3] + (st_idle,)))
        self.assertEqual(res_idle.status, "PASS")
        self.assertIsNone(res_idle.metrics["stations"][3]["corner_imbalance_pct"])

        # Peak > 0, corner sum = 0 -> CRITICAL_BLOCK
        st_drop = replace(base.stations[1], measured_peak_load_kn=5000.0, corner_loads_kn=(0.0, 0.0, 0.0, 0.0))
        res_drop = evaluate_tandem(replace(base, stations=(base.stations[0], st_drop, base.stations[2], base.stations[3])))
        self.assertEqual(res_drop.status, "CRITICAL_BLOCK")
        self.assertIn("tandem_corner_load_sensor_dropout", res_drop.metrics["stations"][1]["finding_codes"])

        # Peak = 0, nonzero UNBALANCED corners (400, 100, 100, 100 -> avg=175, imb=128.57% > 10%)
        # MUST report BOTH sensor inconsistency AND corner imbalance!
        st_zp_unbal = replace(base.stations[3], measured_peak_load_kn=0.0, corner_loads_kn=(400.0, 100.0, 100.0, 100.0))
        res_zpu = evaluate_tandem(replace(base, stations=base.stations[:3] + (st_zp_unbal,)))
        self.assertEqual(res_zpu.status, "FAIL")
        st3_codes = res_zpu.metrics["stations"][3]["finding_codes"]
        self.assertIn("tandem_peak_sensor_inconsistency", st3_codes)
        self.assertIn("tandem_corner_tonnage_imbalance", st3_codes)
        self.assertAlmostEqual(res_zpu.metrics["stations"][3]["corner_imbalance_pct"], 128.57, places=2)

    def test_07_process_based_draw_station_identification_non_first_multiple_and_none(self) -> None:
        base = _normal_case_1_mild_steel()

        # Case A: First station is NOT draw; second station IS draw (OP20_DRAW peak=10000 -> 2400/10000 = 24.0%)
        st0_form = replace(base.stations[0], station_id="OP10_PREFORM", operation_type="form")
        st1_draw = replace(base.stations[1], station_id="OP20_DRAW", operation_type="draw", rated_capacity_kn=20000.0, measured_peak_load_kn=10000.0, corner_loads_kn=(2500.0, 2500.0, 2500.0, 2500.0))
        tr_re = (
            replace(base.transfers[0], from_station_id="OP10_PREFORM", to_station_id="OP20_DRAW"),
            replace(base.transfers[1], from_station_id="OP20_DRAW"),
            base.transfers[2],
        )
        res_non_first = evaluate_tandem(replace(base, stations=(st0_form, st1_draw, base.stations[2], base.stations[3]), transfers=tr_re))
        self.assertEqual(res_non_first.metrics["primary_draw_station_id"], "OP20_DRAW")
        self.assertAlmostEqual(res_non_first.metrics["cushion_to_draw_force_ratio_pct"], 24.0, places=2)

        # Case B: Multiple draw stations (OP10_DRAW and OP20_REDRAW) -> primary is first draw, both reported in map
        st1_redraw = replace(base.stations[1], station_id="OP20_REDRAW", operation_type="draw", measured_peak_load_kn=8000.0, corner_loads_kn=(2000.0, 2000.0, 2000.0, 2000.0))
        tr_multi = (
            replace(base.transfers[0], to_station_id="OP20_REDRAW"),
            replace(base.transfers[1], from_station_id="OP20_REDRAW"),
            base.transfers[2],
        )
        res_multi = evaluate_tandem(replace(base, stations=(base.stations[0], st1_redraw, base.stations[2], base.stations[3]), transfers=tr_multi))
        self.assertEqual(res_multi.metrics["primary_draw_station_id"], "OP10_DRAW")
        self.assertEqual(res_multi.metrics["all_draw_station_ids"], ["OP10_DRAW", "OP20_REDRAW"])
        self.assertAlmostEqual(res_multi.metrics["cushion_to_draw_ratios_by_station"]["OP20_REDRAW"], 30.0, places=2)

        # Case C: No draw station -> cushion_to_draw_force_ratio_pct is None and marked not_applicable
        no_draw_stations = tuple(replace(st, operation_type="form") for st in base.stations)
        res_none = evaluate_tandem(replace(base, stations=no_draw_stations))
        self.assertIsNone(res_none.metrics["primary_draw_station_id"])
        self.assertIsNone(res_none.metrics["cushion_to_draw_force_ratio_pct"])
        self.assertIn("cushion:ratio_to_draw", res_none.metrics["assessment_coverage"]["not_applicable_parameters"])

    def test_08_custom_threshold_profile_validation_rejects_invalid_and_weakened_critical_limits(self) -> None:
        base = _normal_case_1_mild_steel()
        p = default_tandem_profile()

        with self.assertRaises(ValueError):
            evaluate_tandem(base, profile=replace(p, sensor_discrepancy_severity="INVALID"))
        with self.assertRaises(ValueError):
            evaluate_tandem(base, profile=replace(p, station_overload_critical_pct=120.0))  # weakens critical >100% safeguard
        with self.assertRaises(ValueError):
            bad_xfer = replace(p.transfer_margin_min_s, min_value=-0.1)  # weakens below 0.0 s collision boundary
            evaluate_tandem(base, profile=replace(p, transfer_margin_min_s=bad_xfer))
        with self.assertRaises(ValueError):
            bad_load = replace(p.station_load_max_pct, max_value=float("nan"))
            evaluate_tandem(base, profile=replace(p, station_load_max_pct=bad_load))
        with self.assertRaises(ValueError):
            missing_fam = {k: v for k, v in p.thinning_max_pct_by_material.items() if k != "ahss_dp_cp"}
            evaluate_tandem(base, profile=replace(p, thinning_max_pct_by_material=missing_fam))
        with self.assertRaises(TypeError):
            evaluate_tandem(base, profile=replace(p, station_load_max_pct=85.0))  # type: ignore[arg-type]

    def test_09_load_and_transfer_boundaries_and_simultaneous_critical_findings(self) -> None:
        base = _normal_case_1_mild_steel()

        st_85 = replace(base.stations[0], measured_peak_load_kn=17000.0, corner_loads_kn=(4250.0, 4250.0, 4250.0, 4250.0))
        self.assertEqual(evaluate_tandem(replace(base, stations=(st_85,) + base.stations[1:])).status, "PASS")

        st_100 = replace(base.stations[0], measured_peak_load_kn=20000.0, corner_loads_kn=(5000.0, 5000.0, 5000.0, 5000.0))
        self.assertEqual(evaluate_tandem(replace(base, stations=(st_100,) + base.stations[1:])).status, "FAIL")

        st_101 = replace(base.stations[0], measured_peak_load_kn=20200.0, corner_loads_kn=(5050.0, 5050.0, 5050.0, 5050.0))
        res_101 = evaluate_tandem(replace(base, stations=(st_101,) + base.stations[1:]))
        self.assertEqual(res_101.status, "CRITICAL_BLOCK")
        self.assertIn("tandem_station_press_overload", res_101.metrics["stations"][0]["finding_codes"])

        tr_zero = replace(base.transfers[0], transfer_time_s=2.60, available_window_s=2.60)
        self.assertEqual(evaluate_tandem(replace(base, transfers=(tr_zero,) + base.transfers[1:])).status, "FAIL")

        tr_neg = replace(base.transfers[0], transfer_time_s=2.65, available_window_s=2.60)
        res_tn = evaluate_tandem(replace(base, transfers=(tr_neg,) + base.transfers[1:]))
        self.assertEqual(res_tn.status, "CRITICAL_BLOCK")
        self.assertIn("tandem_transfer_negative_margin", res_tn.metrics["transfers"][0]["finding_codes"])

    def test_10_strict_input_validation(self) -> None:
        base = _normal_case_1_mild_steel()
        with self.assertRaises(TypeError):
            evaluate_tandem(replace(base, sheet_thickness_mm=True))
        with self.assertRaises(TypeError):
            evaluate_tandem(replace(base, double_blank_sensor_bypassed="yes"))  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            evaluate_tandem(replace(base, actual_gross_jph_running=-10.0))
        with self.assertRaises(ValueError):
            evaluate_tandem(replace(base, actual_gross_jph_running=float("nan")))
        with self.assertRaises(ValueError):
            bad_op = replace(base.stations[0], operation_type="laser_cut")
            evaluate_tandem(replace(base, stations=(bad_op,) + base.stations[1:]))
        with self.assertRaises(ValueError):
            dup_st = replace(base.stations[1], station_id="OP10_DRAW")
            evaluate_tandem(replace(base, stations=(base.stations[0], dup_st, base.stations[2], base.stations[3])))
        with self.assertRaises(ValueError):
            bad_link = replace(base.transfers[0], to_station_id="OP40_PIERCE")
            evaluate_tandem(replace(base, transfers=(bad_link,) + base.transfers[1:]))


    def test_11_cushion_zero_zone_force_single_and_all_zero(self) -> None:
        base = _normal_case_1_mild_steel()

        # Case A: One zone reports 0.0 kN -> accepted, imbalance = 100.0%, both zero-zone and imbalance FAILs reported
        res_one_zero = evaluate_tandem(
            replace(
                base,
                cushion_zone_forces_kn=(0.0, 600.0, 600.0, 600.0),
                cushion_zone_rated_kn=(800.0, 800.0, 800.0, 800.0),
            )
        )
        self.assertEqual(res_one_zero.status, "FAIL")
        self.assertAlmostEqual(res_one_zero.metrics["cushion_zone_imbalance_pct"], 100.0, places=2)
        self.assertEqual(res_one_zero.metrics["cushion_zone_utilization_pct"], [0.0, 75.0, 75.0, 75.0])
        self.assertIn("cushion:zone_imbalance", res_one_zero.metrics["assessment_coverage"]["assessed_parameters"])
        codes_one = [f.code for f in res_one_zero.findings]
        self.assertIn("tandem_cushion_zone_zero_force", codes_one)
        self.assertIn("tandem_cushion_zone_imbalance", codes_one)

        # Case B: All zones report 0.0 kN while cushion_force_kn > 0 -> no division by zero, FAIL sensor/pressure fault
        res_all_zero_pos = evaluate_tandem(
            replace(
                base,
                cushion_force_kn=2400.0,
                cushion_zone_forces_kn=(0.0, 0.0, 0.0, 0.0),
                cushion_zone_rated_kn=(800.0, 800.0, 800.0, 800.0),
            )
        )
        self.assertEqual(res_all_zero_pos.status, "FAIL")
        self.assertIsNone(res_all_zero_pos.metrics["cushion_zone_imbalance_pct"])
        self.assertEqual(res_all_zero_pos.metrics["cushion_zone_utilization_pct"], [0.0, 0.0, 0.0, 0.0])
        self.assertIn("cushion:zone_imbalance", res_all_zero_pos.metrics["assessment_coverage"]["not_applicable_parameters"])
        all_zero_findings = [f for f in res_all_zero_pos.findings if f.code == "tandem_cushion_all_zones_zero"]
        self.assertEqual(len(all_zero_findings), 1)
        self.assertEqual(all_zero_findings[0].severity, "FAIL")

        # Case C: All zones report 0.0 kN and cushion_force_kn == 0.0 -> no division by zero, WARN advisory
        res_all_zero_idle = evaluate_tandem(
            replace(
                base,
                cushion_force_kn=0.0,
                cushion_zone_forces_kn=(0.0, 0.0, 0.0, 0.0),
                cushion_zone_rated_kn=(800.0, 800.0, 800.0, 800.0),
            )
        )
        self.assertEqual(res_all_zero_idle.status, "WARN")
        self.assertIsNone(res_all_zero_idle.metrics["cushion_zone_imbalance_pct"])
        self.assertIn("cushion:zone_imbalance", res_all_zero_idle.metrics["assessment_coverage"]["not_applicable_parameters"])
        idle_findings = [f for f in res_all_zero_idle.findings if f.code == "tandem_cushion_all_zones_zero"]
        self.assertEqual(len(idle_findings), 1)
        self.assertEqual(idle_findings[0].severity, "WARN")

        # Negative zone force and zero rated capacity must still be rejected
        with self.assertRaises(ValueError):
            evaluate_tandem(replace(base, cushion_zone_forces_kn=(-1.0, 600.0, 600.0, 600.0)))
        with self.assertRaises(ValueError):
            evaluate_tandem(replace(base, cushion_zone_rated_kn=(0.0, 800.0, 800.0, 800.0)))

    def test_12_custom_cpk_threshold_profile_consistency_and_validation(self) -> None:
        base = _normal_case_1_mild_steel()
        p = default_tandem_profile()

        # Consistent custom Cpk profile (PASS >= 1.50, WARN [1.10, 1.50), FAIL < 1.10)
        consistent_spec = replace(p.cpk_spec, min_value=1.10, warn_below=1.50)
        custom_p = replace(p, cpk_warn_min=1.10, cpk_pass_min=1.50, cpk_spec=consistent_spec)

        res_pass = evaluate_tandem(replace(base, dimensional_cpk=1.50), profile=custom_p)
        self.assertEqual(res_pass.status, "PASS")
        self.assertEqual(res_pass.provenance.details["active_cpk_threshold"]["fail_below"], 1.10)
        self.assertEqual(res_pass.provenance.details["active_cpk_threshold"]["warn_below"], 1.50)

        res_warn = evaluate_tandem(replace(base, dimensional_cpk=1.30), profile=custom_p)
        self.assertEqual(res_warn.status, "WARN")
        self.assertIn("tandem_marginal_dimensional_cpk", [f.code for f in res_warn.findings])

        res_fail = evaluate_tandem(replace(base, dimensional_cpk=1.05), profile=custom_p)
        self.assertEqual(res_fail.status, "FAIL")
        self.assertIn("tandem_low_dimensional_cpk", [f.code for f in res_fail.findings])

        # Inconsistent cpk_spec.min_value vs cpk_warn_min -> rejected
        with self.assertRaises(ValueError):
            bad_min = replace(p.cpk_spec, min_value=0.90, warn_below=1.33)
            evaluate_tandem(base, profile=replace(p, cpk_spec=bad_min))

        # Inconsistent cpk_spec.warn_below vs cpk_pass_min -> rejected
        with self.assertRaises(ValueError):
            bad_warn = replace(p.cpk_spec, min_value=1.00, warn_below=1.50)
            evaluate_tandem(base, profile=replace(p, cpk_spec=bad_warn))

        # Non-finite cpk_spec numeric fields -> rejected
        with self.assertRaises(ValueError):
            nan_spec = replace(p.cpk_spec, min_value=float("nan"))
            evaluate_tandem(base, profile=replace(p, cpk_spec=nan_spec))
        with self.assertRaises(ValueError):
            inf_spec = replace(p.cpk_spec, warn_below=float("inf"))
            evaluate_tandem(base, profile=replace(p, cpk_spec=inf_spec))
        with self.assertRaises(ValueError):
            nan_max = replace(p.cpk_spec, max_value=float("nan"))
            evaluate_tandem(base, profile=replace(p, cpk_spec=nan_max))

        # Invalid cpk_spec.max_value below cpk_pass_min -> rejected
        with self.assertRaises(ValueError):
            low_max = replace(p.cpk_spec, max_value=1.20)
            evaluate_tandem(base, profile=replace(p, cpk_spec=low_max))

        # Invalid missing/bool cpk_spec fields -> TypeError
        with self.assertRaises(TypeError):
            none_min = replace(p.cpk_spec, min_value=None)
            evaluate_tandem(base, profile=replace(p, cpk_spec=none_min))
        with self.assertRaises(TypeError):
            bool_warn = replace(p.cpk_spec, warn_below=True)
            evaluate_tandem(base, profile=replace(p, cpk_spec=bool_warn))

        # Inverted cpk_pass_min < cpk_warn_min -> rejected
        with self.assertRaises(ValueError):
            inv_spec = replace(p.cpk_spec, min_value=1.50, warn_below=1.20)
            evaluate_tandem(base, profile=replace(p, cpk_warn_min=1.50, cpk_pass_min=1.20, cpk_spec=inv_spec))


if __name__ == "__main__":
    unittest.main()
