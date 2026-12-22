"""Stage 7.1 Assurance Closure Regression & Independent Reference Benchmark Suite (V4.1).

Covers all 6 corrective workstreams from Principal Technical Assessment 03:
- 7.1A: Evidence authentication semantics (SOURCE_METADATA_PRESENT vs. independent
        SOURCE_AUTHENTICATED via trusted source_verifier; require_raw_content_verification).
- 7.1B: Half-open circuit breaker concurrency (20 concurrent threads after cooldown ->
        exact 1 probe admitted, remaining 19 rejected; success closes, failure reopens).
- 7.1C: Complete evidence lineage path enumeration on diamond DAGs (reachable nodes vs.
        all simple lineage paths vs. shortest lineage paths).
- 7.1D: Strict 64-char hexadecimal validation for AuditLedger payload_digest_sha256.
- 7.1E: Exact chi-square quantile inversion (verified against NIST reference values)
        and dynamic confidence_level derived from z_alpha_2.
- 7.1F: Independent AIAG MSA 4th Edition Gage R&R reference benchmarking across
        multiple balanced study designs (3x10x3, 2x5x2, 3x15x2).
"""

from __future__ import annotations

import hashlib
import math
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from core.audit_ledger import AuditLedger, LedgerEntry, verify_ledger_integrity
from core.evidence_graph import (
    EVIDENCE_GRAPH_MODULE_VERSION,
    EVIDENCE_GRAPH_SCHEMA_VERSION,
    EngineeringEvidenceGraph,
    EvidenceEdge,
    EvidenceNode,
    explain_conclusion,
)
from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
)
from engineering.metrology_uncertainty import (
    compute_capability_confidence_intervals,
    d2_constant,
    evaluate_gage_rr,
    exact_chi2_quantile,
)
from engineering.spc import SpecLimits, parse_batch_csv
from orchestration.llm_adapter import (
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    ProviderConfig,
)
from orchestration.provider_resilience import ResiliencePolicy, ResilientLLMProvider


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_clean_csv(n: int = 30) -> str:
    lines = ["row_id,timestamp,value,unit"]
    for i in range(n):
        offset = ((i % 5) - 2) * 0.002
        lines.append(f"{i+1},2026-12-20T08:{i:02d}:00Z,{10.00 + offset:.4f},mm")
    return "\n".join(lines) + "\n"


def _make_packet(
    *,
    include_scope: bool = True,
    include_raw_cal: bool = True,
    require_raw_content_verification: bool = False,
) -> CommissioningPacket:
    csv_text = _make_clean_csv(30)
    spec = SpecLimits("burr_height_mm", "mm", 9.90, 10.10, 10.00)
    _, csv_digest = parse_batch_csv(csv_text, expected_unit="mm", require_monotonic_timestamps=True)
    spec_content = "SPEC-REV-C|BURR_MAX=0.05mm"
    cal_content = "CAL-CERT-042|UNCERTAINTY=0.001mm"
    return CommissioningPacket(
        source_run_id="PKT-STAGE71-001",
        line_id="PRESS-BL-07",
        part_number="PART-EV-900",
        evaluated_at="2026-12-20T09:00:00Z",
        spec=spec,
        batch_csv=csv_text,
        require_evidence_authenticity=include_scope,
        require_raw_content_verification=require_raw_content_verification,
        artifacts=(
            EvidenceArtifact(
                artifact_id="SPEC-BL-007",
                artifact_type="spec_sheet",
                recorded_at="2026-12-01T00:00:00Z",
                source_system="PLM-Teamcenter",
                metadata={"source": "PLM"},
                source_record_id="TC-900-REV-C",
                revision="C",
                content_sha256=_sha256(spec_content),
                raw_content=spec_content,
                applicable_equipment_id="PRESS-BL-07" if include_scope else None,
                applicable_part_number="PART-EV-900" if include_scope else None,
            ),
            EvidenceArtifact(
                artifact_id="CAL-GAUGE-042",
                artifact_type="calibration_record",
                recorded_at="2026-12-10T00:00:00Z",
                source_system="Metrology-LIMS",
                metadata={"source": "LIMS"},
                source_record_id="LIMS-CAL-042",
                revision="1",
                content_sha256=_sha256(cal_content),
                raw_content=cal_content if include_raw_cal else None,
                applicable_equipment_id="PRESS-BL-07" if include_scope else None,
                applicable_part_number="PART-EV-900" if include_scope else None,
            ),
            EvidenceArtifact(
                artifact_id="SPC-RUN-007",
                artifact_type="batch_telemetry_csv",
                recorded_at="2026-12-20T08:55:00Z",
                source_system="MES-QMS",
                metadata={"source": "MES"},
                source_record_id="MES-BATCH-007",
                revision="1",
                content_sha256=csv_digest,
                applicable_equipment_id="PRESS-BL-07" if include_scope else None,
                applicable_part_number="PART-EV-900" if include_scope else None,
            ),
        ),
    )


class TestStage71A_EvidenceAuthenticationSemantics(unittest.TestCase):
    """7.1A: Metadata presence != independent source authentication."""

    def test_01_metadata_only_never_claims_source_authenticated(self):
        # Without scope binding and without an independent source_verifier, state stops at
        # SOURCE_METADATA_PRESENT (never SOURCE_AUTHENTICATED) and artifact_source_authenticated is False.
        pkt = _make_packet(include_scope=False)
        reg = evaluate_commissioning_packet(pkt)
        self.assertEqual(reg.artifact_verification_states["SPEC-BL-007"], "SOURCE_METADATA_PRESENT")
        self.assertEqual(reg.artifact_verification_states["CAL-GAUGE-042"], "SOURCE_METADATA_PRESENT")
        self.assertFalse(reg.artifact_source_authenticated["SPEC-BL-007"])
        self.assertFalse(reg.artifact_source_authenticated["CAL-GAUGE-042"])

    def test_02_independent_source_verifier_grants_or_blocks_source_authentication(self):
        pkt = _make_packet(include_scope=False)
        # Trusted verifier accepts SPEC & SPC, rejects fabricated CAL certificate
        reg_verified = evaluate_commissioning_packet(
            pkt,
            source_verifier=lambda art: art.artifact_id in {"SPEC-BL-007", "CAL-GAUGE-042", "SPC-RUN-007"},
        )
        self.assertEqual(reg_verified.artifact_verification_states["CAL-GAUGE-042"], "SOURCE_AUTHENTICATED")
        self.assertTrue(reg_verified.artifact_source_authenticated["CAL-GAUGE-042"])

        reg_rejected = evaluate_commissioning_packet(
            pkt,
            source_verifier=lambda art: art.artifact_id != "CAL-GAUGE-042",
        )
        self.assertEqual(reg_rejected.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(reg_rejected.artifact_verification_states["CAL-GAUGE-042"], "FAILED_VERIFICATION")
        self.assertFalse(reg_rejected.artifact_source_authenticated["CAL-GAUGE-042"])
        self.assertNotIn("CAL-GAUGE-042", reg_rejected.verified_artifact_ids)
        self.assertIn("commissioning_source_authentication_failed", {a.finding_code for a in reg_rejected.actions})

    def test_03_require_raw_content_verification_blocks_missing_raw_payload(self):
        pkt = _make_packet(include_scope=True, include_raw_cal=False, require_raw_content_verification=True)
        reg = evaluate_commissioning_packet(pkt)
        self.assertEqual(reg.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(reg.artifact_verification_states["CAL-GAUGE-042"], "FAILED_VERIFICATION")
        self.assertIn("commissioning_missing_raw_content_for_verification", {a.finding_code for a in reg.actions})


class _ControlledProbeProvider(LLMProvider):
    """Synchronized test provider to deterministically test 20-thread HALF_OPEN concurrency."""

    def __init__(self, *, probe_succeeds: bool) -> None:
        super().__init__(ProviderConfig(provider_name="mock_probe", model_name="test-model"))
        self._lock = threading.Lock()
        self.should_fail = True
        self.probe_succeeds = probe_succeeds
        self.probe_calls = 0
        self.probe_entered = threading.Event()
        self.release_probe = threading.Event()

    def generate(self, request: LLMRequest) -> LLMResponse:
        with self._lock:
            if self.should_fail:
                raise LLMProviderError("Transient 503 outage", is_transient=True)
            self.probe_calls += 1
        self.probe_entered.set()
        self.release_probe.wait(timeout=2.0)
        if not self.probe_succeeds:
            raise LLMProviderError("Probe failed 503", is_transient=True)
        return LLMResponse(
            provider_name="mock_probe",
            model_name="test-model",
            raw_text='{"ok": true}',
            parsed_json={"ok": True},
        )


class TestStage71B_HalfOpenCircuitBreakerConcurrency(unittest.TestCase):
    """7.1B: Exact 1-probe reservation under 20 concurrent threads after cooldown."""

    def _run_20_thread_half_open_test(self, *, probe_succeeds: bool) -> None:
        now = [0.0]
        inner = _ControlledProbeProvider(probe_succeeds=probe_succeeds)
        resilient = ResilientLLMProvider(
            inner,
            policy=ResiliencePolicy(max_retries=0, base_backoff_s=0.0, failure_threshold=1, cooldown_s=10.0),
            clock_fn=lambda: now[0],
            sleep_fn=lambda _: None,
        )
        req = LLMRequest(role="specialist", system_prompt="sys", user_prompt="usr")

        # Trip circuit to OPEN at t=0
        with self.assertRaises(LLMProviderError):
            resilient.generate(req)
        self.assertEqual(resilient.circuit_state, "OPEN")

        # Advance clock past cooldown so circuit becomes HALF_OPEN
        now[0] = 15.0
        inner.should_fail = False
        self.assertEqual(resilient.circuit_state, "HALF_OPEN")

        start_barrier = threading.Barrier(20)
        outcomes = []
        outcomes_lock = threading.Lock()

        def _worker(_: int) -> None:
            start_barrier.wait()
            try:
                resilient.generate(req)
                with outcomes_lock:
                    outcomes.append("OK")
            except LLMProviderError as exc:
                with outcomes_lock:
                    outcomes.append(f"ERR:{exc}")

        with ThreadPoolExecutor(max_workers=20) as pool:
            futs = [pool.submit(_worker, i) for i in range(20)]
            # Wait for the single probe to enter the wrapped provider, let other 19 hit lock, then release
            self.assertTrue(inner.probe_entered.wait(timeout=2.0))
            threading.Event().wait(0.05)
            inner.release_probe.set()
            for f in futs:
                f.result()

        self.assertEqual(inner.probe_calls, 1)
        snap = resilient.telemetry()
        self.assertEqual(snap.circuit_open_rejections, 19)
        if probe_succeeds:
            self.assertEqual(outcomes.count("OK"), 1)
            self.assertEqual(resilient.circuit_state, "CLOSED")
        else:
            self.assertEqual(outcomes.count("OK"), 0)
            self.assertEqual(resilient.circuit_state, "OPEN")

    def test_04_half_open_20_threads_single_probe_success_closes_circuit(self):
        self._run_20_thread_half_open_test(probe_succeeds=True)

    def test_05_half_open_20_threads_single_probe_failure_reopens_circuit(self):
        self._run_20_thread_half_open_test(probe_succeeds=False)


class TestStage71C_DiamondEvidenceLineagePaths(unittest.TestCase):
    """7.1C: Complete lineage path enumeration vs. node reachability on diamond DAG."""

    def test_06_diamond_graph_enumerates_both_upstream_and_downstream_paths(self):
        nodes = (
            EvidenceNode("material:COIL-01", "material", "Material Batch", {}),
            EvidenceNode("run:RUN-01", "run", "Production Run", {}),
            EvidenceNode("spc:RUN-01", "spc", "SPC", {}),
            EvidenceNode("physics:RUN-01", "physics", "Physics", {}),
            EvidenceNode("finding:F-01", "finding", "Engineering Finding", {}),
        )
        edges = (
            EvidenceEdge("material:COIL-01", "run:RUN-01", "FED_INTO"),
            EvidenceEdge("run:RUN-01", "spc:RUN-01", "EVALUATED_BY"),
            EvidenceEdge("run:RUN-01", "physics:RUN-01", "EVALUATED_BY"),
            EvidenceEdge("spc:RUN-01", "finding:F-01", "PRODUCED"),
            EvidenceEdge("physics:RUN-01", "finding:F-01", "PRODUCED"),
        )
        graph = EngineeringEvidenceGraph(
            schema_version=EVIDENCE_GRAPH_SCHEMA_VERSION,
            module_version=EVIDENCE_GRAPH_MODULE_VERSION,
            source_run_id="RUN-01",
            gate_status="REVIEW_REQUIRED",
            nodes=nodes,
            edges=edges,
            graph_digest_sha256="a" * 64,
        )

        exp_up = explain_conclusion(graph, "finding:F-01")
        reachable_ids = {n["node_id"] for n in exp_up["reachable_upstream_nodes"]}
        self.assertEqual(reachable_ids, {"spc:RUN-01", "physics:RUN-01", "run:RUN-01", "material:COIL-01"})
        expected_up_paths = [
            ["finding:F-01", "spc:RUN-01", "run:RUN-01", "material:COIL-01"],
            ["finding:F-01", "physics:RUN-01", "run:RUN-01", "material:COIL-01"],
        ]
        self.assertEqual(len(exp_up["all_upstream_lineage_paths"]), 2)
        for path in expected_up_paths:
            self.assertIn(path, exp_up["all_upstream_lineage_paths"])
        self.assertIn("material:COIL-01", exp_up["shortest_upstream_lineage_paths"])
        self.assertFalse(exp_up["upstream_paths_truncated"])

        exp_down = explain_conclusion(graph, "material:COIL-01")
        self.assertEqual(len(exp_down["all_downstream_impact_paths"]), 2)
        self.assertIn(
            ["material:COIL-01", "run:RUN-01", "spc:RUN-01", "finding:F-01"],
            exp_down["all_downstream_impact_paths"],
        )
        self.assertIn(
            ["material:COIL-01", "run:RUN-01", "physics:RUN-01", "finding:F-01"],
            exp_down["all_downstream_impact_paths"],
        )


class TestStage71D_AuditDigestHexValidation(unittest.TestCase):
    """7.1D: Strict 64-character hexadecimal validation on AuditLedger."""

    def test_07_non_hex_64_char_digest_rejected_on_append_and_verify(self):
        ledger = AuditLedger()
        for bad_digest in ("z" * 64, "g" * 64, "0" * 63 + "!"):
            with self.assertRaises(ValueError):
                ledger.append(
                    timestamp_utc="2026-12-20T09:00:00Z",
                    event_type="commissioning_evaluation",
                    source_run_id="RUN-01",
                    actor_id="engine",
                    gate_status="PASS",
                    payload_digest_sha256=bad_digest,
                )

        # Even if a malformed LedgerEntry is injected directly, verify_ledger_integrity catches it
        bad_entry = LedgerEntry(
            sequence_index=0,
            timestamp_utc="2026-12-20T09:00:00Z",
            event_type="commissioning_evaluation",
            source_run_id="RUN-01",
            actor_id="engine",
            gate_status="PASS",
            payload_digest_sha256="z" * 64,
            prev_entry_sha256="0" * 64,
            entry_sha256="a" * 64,
            summary="bad",
        )
        report = verify_ledger_integrity((bad_entry,))
        self.assertFalse(report.valid)
        self.assertTrue(any("hexadecimal" in v.lower() for v in report.violations))


class TestStage71E_ExactChi2AndDynamicConfidenceLevel(unittest.TestCase):
    """7.1E: Exact chi-square quantile inversion and dynamic confidence_level."""

    def test_08_exact_chi2_quantile_matches_nist_reference_table(self):
        # Reference values from NIST / Abramowitz & Stegun chi-square tables
        self.assertAlmostEqual(exact_chi2_quantile(1, 0.975), 5.023886, places=4)
        self.assertAlmostEqual(exact_chi2_quantile(10, 0.025), 3.246973, places=4)
        self.assertAlmostEqual(exact_chi2_quantile(10, 0.975), 20.483177, places=4)
        self.assertAlmostEqual(exact_chi2_quantile(29, 0.025), 16.047072, places=4)
        self.assertAlmostEqual(exact_chi2_quantile(29, 0.975), 45.722286, places=4)

    def test_09_dynamic_confidence_level_scales_with_z_alpha_2(self):
        r90 = compute_capability_confidence_intervals(
            sample_size=30, cpk=1.50, cp=1.60, z_alpha_2=1.6448536269514722
        )
        r95 = compute_capability_confidence_intervals(
            sample_size=30, cpk=1.50, cp=1.60, z_alpha_2=1.959963984540054
        )
        r99 = compute_capability_confidence_intervals(
            sample_size=30, cpk=1.50, cp=1.60, z_alpha_2=2.5758293035489004
        )
        self.assertAlmostEqual(r90.confidence_level, 0.90, places=4)
        self.assertAlmostEqual(r95.confidence_level, 0.95, places=4)
        self.assertAlmostEqual(r99.confidence_level, 0.99, places=4)
        # Higher confidence level must strictly widen the Cp interval
        self.assertGreater(r90.cp_lcl_95, r95.cp_lcl_95)
        self.assertGreater(r95.cp_lcl_95, r99.cp_lcl_95)
        self.assertLess(r90.cp_ucl_95, r95.cp_ucl_95)
        self.assertLess(r95.cp_ucl_95, r99.cp_ucl_95)
        self.assertIn("99.0%", r99.note)


class TestStage71F_AIAGReferenceBenchmarks(unittest.TestCase):
    """7.1F: Independent mathematical benchmarking of Gage R&R against AIAG MSA formulas."""

    def _independent_aiag_reference(self, measurements: dict[str, list[list[float]]], tolerance: float) -> dict[str, float]:
        ops = list(measurements.keys())
        n_ops = len(ops)
        n_parts = len(measurements[ops[0]])
        n_trials = len(measurements[ops[0]][0])

        # Hand-derived AIAG MSA 4th Ed. Average-and-Range equations using authoritative d2 constants
        # Hardcoded published AIAG MSA 4th Ed. Table C constants (NOT imported from module under test!)
        k1 = {2: 1.0 / 1.128, 3: 1.0 / 1.693}[n_trials]
        k2 = {2: 1.0 / 1.41421, 3: 1.0 / 1.91155}[n_ops]
        k3 = {5: 1.0 / 2.48124, 10: 1.0 / 3.17905, 15: 1.0 / 3.55327}[n_parts]

        r_bar_bar = sum(
            max(measurements[op][p]) - min(measurements[op][p])
            for op in ops
            for p in range(n_parts)
        ) / (n_ops * n_parts)

        op_means = [
            sum(val for part in measurements[op] for val in part) / (n_parts * n_trials)
            for op in ops
        ]
        x_diff = max(op_means) - min(op_means)

        part_means = [
            sum(measurements[op][p][t] for op in ops for t in range(n_trials)) / (n_ops * n_trials)
            for p in range(n_parts)
        ]
        rp = max(part_means) - min(part_means)

        ev = r_bar_bar * k1
        av_sq = (x_diff * k2) ** 2 - (ev ** 2) / (n_parts * n_trials)
        av = math.sqrt(max(0.0, av_sq))
        grr = math.sqrt(ev ** 2 + av ** 2)
        pv = rp * k3
        tv = math.sqrt(grr ** 2 + pv ** 2)
        pct_sv = 100.0 * (grr / tv)
        pct_tol = 100.0 * (6.0 * grr / tolerance)
        ndc = max(1, int(math.floor(1.41 * (pv / grr))))
        return {
            "ev": ev,
            "av": av,
            "grr": grr,
            "pv": pv,
            "tv": tv,
            "pct_sv": pct_sv,
            "pct_tol": pct_tol,
            "ndc": ndc,
        }

    def test_10_aiag_msa_4th_edition_canonical_3x10x3_reference_dataset(self):
        # Canonical AIAG MSA 4th Edition Ch. III Sec. B 10-part x 3-appraiser x 3-trial dataset
        aiag_3x10x3 = {
            "Appraiser_A": [
                [0.29, 0.41, 0.64], [-0.56, -0.68, -0.58], [1.34, 1.17, 1.27],
                [0.47, 0.50, 0.64], [-0.80, -0.92, -0.84], [0.02, -0.11, -0.21],
                [0.59, 0.75, 0.66], [-0.31, -0.20, -0.17], [2.26, 1.99, 2.01],
                [-1.36, -1.25, -1.31],
            ],
            "Appraiser_B": [
                [0.08, 0.25, 0.07], [-0.47, -1.22, -0.68], [1.19, 0.94, 1.34],
                [0.01, 1.03, 0.20], [-0.56, -1.20, -1.28], [-0.20, 0.22, 0.06],
                [0.47, 0.55, 0.83], [-0.63, 0.08, -0.34], [1.80, 2.12, 2.19],
                [-1.68, -1.62, -1.50],
            ],
            "Appraiser_C": [
                [0.04, -0.11, -0.15], [-1.38, -1.13, -0.96], [0.88, 1.09, 0.67],
                [0.14, 0.20, 0.11], [-1.46, -1.07, -1.45], [-0.29, -0.67, -0.49],
                [0.02, 0.01, 0.21], [-0.46, -0.56, -0.49], [1.77, 1.45, 1.87],
                [-1.49, -1.77, -2.16],
            ],
        }
        ref = self._independent_aiag_reference(aiag_3x10x3, tolerance=6.0)
        res = evaluate_gage_rr(
            aiag_3x10x3,
            parameter_name="aiag_reference_feature",
            unit="mm",
            tolerance=6.0,
            acceptance_basis="study_variation",
        )
        self.assertAlmostEqual(res.sigma_ev_repeatability, ref["ev"], places=5)
        self.assertAlmostEqual(res.sigma_av_reproducibility, ref["av"], places=5)
        self.assertAlmostEqual(res.sigma_grr, ref["grr"], places=5)
        self.assertAlmostEqual(res.sigma_pv_part_variation, ref["pv"], places=5)
        self.assertAlmostEqual(res.sigma_tv_total_variation, ref["tv"], places=5)
        self.assertAlmostEqual(res.pct_grr_study_variation, ref["pct_sv"], places=2)
        self.assertAlmostEqual(res.pct_grr_tolerance, ref["pct_tol"], places=2)
        self.assertEqual(res.ndc, ref["ndc"])

    def test_11_independent_reference_benchmark_2x5x2_and_3x15x2_designs(self):
        # Design A: 2 appraisers x 5 parts x 2 trials (d2(2)=1.128, d2(5)=2.326)
        design_2x5x2 = {
            "Op1": [[10.01, 10.03], [10.12, 10.10], [9.92, 9.95], [10.25, 10.22], [9.80, 9.83]],
            "Op2": [[10.02, 10.05], [10.14, 10.11], [9.95, 9.96], [10.27, 10.24], [9.82, 9.84]],
        }
        ref_a = self._independent_aiag_reference(design_2x5x2, tolerance=1.0)
        res_a = evaluate_gage_rr(design_2x5x2, parameter_name="gap_a", unit="mm", tolerance=1.0)
        self.assertAlmostEqual(res_a.sigma_grr, ref_a["grr"], places=5)
        self.assertAlmostEqual(res_a.sigma_pv_part_variation, ref_a["pv"], places=5)
        self.assertAlmostEqual(res_a.pct_grr_tolerance, ref_a["pct_tol"], places=2)
        self.assertEqual(res_a.ndc, ref_a["ndc"])

        # Design B: 3 appraisers x 15 parts x 2 trials (exercises k=15 in authoritative d2 table)
        base_parts = [9.70 + 0.04 * i for i in range(15)]
        design_3x15x2 = {
            "Op1": [[p - 0.003, p + 0.003] for p in base_parts],
            "Op2": [[p - 0.001, p + 0.005] for p in base_parts],
            "Op3": [[p - 0.004, p + 0.002] for p in base_parts],
        }
        ref_b = self._independent_aiag_reference(design_3x15x2, tolerance=1.0)
        res_b = evaluate_gage_rr(design_3x15x2, parameter_name="gap_b", unit="mm", tolerance=1.0)
        self.assertAlmostEqual(res_b.sigma_grr, ref_b["grr"], places=5)
        self.assertAlmostEqual(res_b.sigma_pv_part_variation, ref_b["pv"], places=5)
        self.assertAlmostEqual(res_b.pct_grr_study_variation, ref_b["pct_sv"], places=2)
        self.assertEqual(res_b.ndc, ref_b["ndc"])


if __name__ == "__main__":
    unittest.main()
