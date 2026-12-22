"""Stage 7 Engineering Assurance & Scientific Validation Regression Suite (V4).

Covers all 8 workstreams remediating Principal Technical Assessment 02:
- 7A: Authoritative d2 constants (k=2..25, fail-closed outside range), separate
      %Tolerance vs %Study Variation acceptance policies, exact chi-square Cp CI.
- 7B: Dimensional unit conversion fix (% <-> ratio, mm <-> um, kN <-> N, MPa <-> Pa)
      and APPROVED_MODEL_REGISTRY provenance enforcement.
- 7C: Strict SPC policy negative lag-1 autocorrelation flagging, coarse measurement
      resolution capability downgrade, and Gage R&R coupling into SPC classification.
- 7D: Universal raw_content SHA-256 verification across all EvidenceArtifact types,
      granular per-artifact verification states, and verified_artifact_ids integrity.
- 7E: Mandatory requested_by_id separation-of-duties enforcement (case-insensitive).
- 7F: Transitive upstream lineage & downstream impact traversal in explain_conclusion().
- 7G: External HMAC-SHA256 ledger anchor checkpoints detecting full-chain local rewrites
      and truncation.
- 7H: Thread-safe ResilientLLMProvider circuit breaker and immediate permanent-error
      failure without burning retry budgets.
"""

from __future__ import annotations

import hashlib
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from core.audit_ledger import (
    AuditLedger,
    create_hmac_anchor_checkpoint,
    verify_ledger_against_anchor,
    verify_ledger_integrity,
)
from core.evidence_graph import build_engineering_evidence_graph, explain_conclusion
from engineering.commissioning import (
    CommissioningPacket,
    EvidenceArtifact,
    evaluate_commissioning_packet,
    record_human_signoff,
)
from engineering.metrology_uncertainty import (
    AUTHORITATIVE_D2_TABLE,
    compute_capability_confidence_intervals,
    d2_constant,
    evaluate_gage_rr,
)
from engineering.spc import (
    SPCPolicyProfile,
    parse_batch_csv,
    SpecLimits,
    evaluate_spc_batch,
    strict_spc_policy,
)
from orchestration.claim_validator import (
    APPROVED_MODEL_REGISTRY,
    EngineeringClaim,
    convert_unit_value,
    is_approved_model_provenance,
    validate_engineering_claims,
)
from orchestration.llm_adapter import DeterministicGroundedMockProvider, LLMProvider, LLMProviderError, LLMRequest, LLMResponse, ProviderConfig
from orchestration.multi_agent import CommissioningOrchestrator
from orchestration.provider_resilience import (
    ResiliencePolicy,
    ResilientLLMProvider,
    is_transient_provider_error,
)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _make_clean_csv(n: int = 30, base: float = 10.00, step: float = 0.002) -> str:
    lines = ["row_id,timestamp,value,unit"]
    for i in range(n):
        offset = ((i % 5) - 2) * step
        lines.append(f"{i+1},2026-12-20T08:{i:02d}:00Z,{base + offset:.4f},mm")
    return "\n".join(lines) + "\n"


def _make_authenticated_packet(
    *,
    spec_content: str = "SPEC-REV-C|BURR_MAX=0.05mm",
    spec_sha_override: str | None = None,
    cal_content: str = "CAL-CERT-042|UNCERTAINTY=0.001mm",
    cal_sha_override: str | None = None,
    require_authenticity: bool = True,
) -> CommissioningPacket:
    csv_text = _make_clean_csv(30)
    spec = SpecLimits(
        parameter_name="burr_height_mm",
        unit="mm",
        lsl=9.90,
        usl=10.10,
        target=10.00,
    )
    _, normalized_csv_digest = parse_batch_csv(csv_text, expected_unit="mm", require_monotonic_timestamps=True)
    return CommissioningPacket(
        source_run_id="PKT-STAGE7-001",
        line_id="PRESS-BL-07",
        part_number="PART-EV-900",
        evaluated_at="2026-12-20T09:00:00Z",
        spec=spec,
        batch_csv=csv_text,
        require_evidence_authenticity=require_authenticity,
        artifacts=(
            EvidenceArtifact(
                artifact_id="SPEC-BL-007",
                artifact_type="spec_sheet",
                recorded_at="2026-12-01T00:00:00Z",
                source_system="PLM-Teamcenter",
                metadata={"source": "PLM"},
                source_record_id="TC-900-REV-C",
                revision="C",
                content_sha256=spec_sha_override or _sha256(spec_content),
                raw_content=spec_content,
                applicable_equipment_id="PRESS-BL-07",
                applicable_part_number="PART-EV-900",
            ),
            EvidenceArtifact(
                artifact_id="CAL-GAUGE-042",
                artifact_type="calibration_record",
                recorded_at="2026-12-10T00:00:00Z",
                source_system="Metrology-LIMS",
                metadata={"source": "LIMS"},
                source_record_id="LIMS-CAL-042",
                revision="1",
                content_sha256=cal_sha_override or _sha256(cal_content),
                raw_content=cal_content,
                applicable_equipment_id="PRESS-BL-07",
                applicable_part_number="PART-EV-900",
            ),
            EvidenceArtifact(
                artifact_id="SPC-RUN-007",
                artifact_type="batch_telemetry_csv",
                recorded_at="2026-12-20T08:55:00Z",
                source_system="MES-QMS",
                metadata={"source": "MES"},
                source_record_id="MES-BATCH-007",
                revision="1",
                content_sha256=normalized_csv_digest,
                applicable_equipment_id="PRESS-BL-07",
                applicable_part_number="PART-EV-900",
            ),
        ),
    )


class TestStage7WorkstreamA_Metrology(unittest.TestCase):
    """7A: Authoritative d2 table, %Tolerance vs %SV policy separation, exact Cp CI."""

    def test_01_authoritative_d2_table_exact_values_and_fail_closed(self):
        self.assertAlmostEqual(d2_constant(2), 1.128, places=3)
        self.assertAlmostEqual(d2_constant(10), 3.078, places=3)
        self.assertAlmostEqual(d2_constant(11), 3.173, places=3)
        self.assertAlmostEqual(d2_constant(15), 3.472, places=3)
        self.assertAlmostEqual(d2_constant(20), 3.735, places=3)
        self.assertAlmostEqual(d2_constant(25), 3.931, places=3)
        self.assertEqual(len(AUTHORITATIVE_D2_TABLE), 24)
        with self.assertRaises(ValueError):
            d2_constant(1)
        with self.assertRaises(ValueError):
            d2_constant(26)

    def test_02_separate_tolerance_vs_study_variation_acceptance_policies(self):
        # Construct measurements with low %Tolerance (wide tolerance=5.0) but high %SV
        # (very small part-to-part variation relative to repeatability).
        measurements = {
            "OpA": [[10.00, 10.04], [10.01, 10.05], [10.02, 10.06], [10.00, 10.04], [10.01, 10.05]],
            "OpB": [[10.01, 10.05], [10.02, 10.06], [10.01, 10.05], [10.00, 10.04], [10.02, 10.06]],
        }
        res_tol = evaluate_gage_rr(
            measurements,
            parameter_name="gap_mm",
            unit="mm",
            tolerance=5.0,
            acceptance_basis="tolerance",
            min_ndc=1,
        )
        res_sv = evaluate_gage_rr(
            measurements,
            parameter_name="gap_mm",
            unit="mm",
            tolerance=5.0,
            acceptance_basis="study_variation",
            min_ndc=1,
        )
        res_both = evaluate_gage_rr(
            measurements,
            parameter_name="gap_mm",
            unit="mm",
            tolerance=5.0,
            acceptance_basis="both",
            min_ndc=1,
        )
        self.assertEqual(res_tol.tolerance_gate_status, "PASS")
        self.assertEqual(res_tol.study_variation_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res_tol.gate_status, "PASS")
        self.assertEqual(res_sv.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res_both.gate_status, "CRITICAL_BLOCK")
        with self.assertRaises(ValueError):
            evaluate_gage_rr(
                measurements,
                parameter_name="gap_mm",
                unit="mm",
                tolerance=5.0,
                acceptance_basis="invalid_mode",
            )

    def test_03_exact_cp_chi_square_confidence_interval(self):
        report = compute_capability_confidence_intervals(
            sample_size=40,
            cpk=1.50,
            cp=1.65,
            ppk=1.48,
        )
        self.assertIsNotNone(report.cp_point)
        self.assertIsNotNone(report.cp_lcl_95)
        self.assertIsNotNone(report.cp_ucl_95)
        self.assertAlmostEqual(report.cp_point, 1.65, places=4)
        self.assertLess(report.cp_lcl_95, report.cp_point)
        self.assertGreater(report.cp_ucl_95, report.cp_point)


class TestStage7WorkstreamB_ClaimValidator(unittest.TestCase):
    """7B: Dimensional unit conversions and approved model provenance registry."""

    def test_04_percentage_ratio_and_si_unit_conversions(self):
        self.assertAlmostEqual(convert_unit_value(90, "%", "ratio"), 0.9, places=6)
        self.assertAlmostEqual(convert_unit_value(0.9, "ratio", "%"), 90.0, places=6)
        self.assertAlmostEqual(convert_unit_value(0.15, "mm", "um"), 150.0, places=6)
        self.assertAlmostEqual(convert_unit_value(2.5, "kN", "N"), 2500.0, places=6)
        self.assertAlmostEqual(convert_unit_value(1.5, "MPa", "Pa"), 1_500_000.0, places=6)
        with self.assertRaises(ValueError):
            convert_unit_value(10.0, "mm", "kN")
        with self.assertRaises(ValueError):
            convert_unit_value(50.0, "%", "mm")

    def test_05_approved_model_provenance_blocks_fabricated_sources(self):
        self.assertIn("spc", APPROVED_MODEL_REGISTRY)
        self.assertTrue(is_approved_model_provenance("spc", "spc.v1.2.0"))
        self.assertFalse(is_approved_model_provenance("hallucinated_llm_solver", "v99.0"))
        self.assertFalse(is_approved_model_provenance("spc", "spc.v999.0.0"))

        reg = evaluate_commissioning_packet(_make_authenticated_packet())
        bad_claim = EngineeringClaim(
            claim_id="CLM-BAD-MODEL",
            parameter="sample_size",
            value=30.0,
            unit="count",
            comparison_operator="==",
            evidence_refs=("SPC-RUN-007",),
            calculation_source="llm_mental_math",
            calculation_version="v0.1",
        )
        issues = validate_engineering_claims(
            (bad_claim,),
            reg,
            frozenset(reg.verified_artifact_ids),
        )
        codes = {issue.violation_code for issue in issues}
        self.assertIn("critic_unapproved_calculation_source", codes)


class TestStage7WorkstreamC_SPC(unittest.TestCase):
    """7C: Strict negative autocorrelation, coarse resolution downgrade, Gage R&R coupling."""

    def test_06_strict_policy_flags_negative_autocorrelation(self):
        lines = ["row_id,timestamp,value,unit"]
        for i in range(30):
            val = 10.01 if i % 2 == 0 else 9.99
            lines.append(f"{i+1},2026-12-20T08:{i:02d}:00Z,{val:.4f},mm")
        csv_text = "\n".join(lines) + "\n"
        res = evaluate_spc_batch(
            csv_text,
            SpecLimits(parameter_name="burr_height_mm", unit="mm", lsl=9.90, usl=10.10, target=10.00),
            policy=strict_spc_policy(),
        )
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_negative_autocorrelation_warning", codes)
        self.assertNotEqual(res.capability_summary.capability_classification, "validated_capability")

    def test_07_coarse_gauge_resolution_downgrades_validated_capability(self):
        # >50% zero moving ranges (16/29 = 55.2%) while keeping I-chart, MR-chart, and lag-1 stable
        vals = [
            10.00, 10.00, 10.01, 10.01, 10.00, 10.00, 9.99, 9.99, 10.00, 10.00,
            10.01, 10.01, 10.00, 10.00, 9.99, 9.99, 10.00, 10.00, 10.01, 10.01,
            10.00, 10.00, 9.99, 9.99, 10.00, 10.00, 10.01, 10.01, 10.00, 10.00,
        ]
        lines = ["row_id,timestamp,value,unit"]
        for i, v in enumerate(vals):
            lines.append(f"{i+1},2026-12-20T08:{i:02d}:00Z,{v:.4f},mm")
        csv_text = "\n".join(lines) + "\n"
        policy = SPCPolicyProfile(
            enabled_nelson_rules=(1,),
            enforce_distributional_checks=True,
        )
        res = evaluate_spc_batch(
            csv_text,
            SpecLimits(parameter_name="burr_height_mm", unit="mm", lsl=9.80, usl=10.20, target=10.00),
            policy=policy,
        )
        codes = {f["code"] for f in res.findings}
        self.assertIn("spc_coarse_gauge_resolution_warning", codes)
        self.assertNotEqual(res.capability_summary.capability_classification, "validated_capability")
        self.assertEqual(res.capability_summary.capability_classification, "provisional_measurement_uncertainty")

    def test_08_gage_rr_coupling_blocks_and_downgrades_spc_capability(self):
        csv_text = _make_clean_csv(30)
        spec = SpecLimits(parameter_name="burr_height_mm", unit="mm", lsl=9.90, usl=10.10, target=10.00)

        # Blocked Gage R&R (>30% tolerance)
        bad_gage = evaluate_gage_rr(
            {
                "OpA": [[10.00, 10.08], [10.01, 10.09], [10.00, 10.08]],
                "OpB": [[10.02, 10.10], [10.01, 10.09], [10.02, 10.10]],
            },
            parameter_name="burr_height_mm",
            unit="mm",
            tolerance=0.20,
            acceptance_basis="tolerance",
        )
        self.assertEqual(bad_gage.gate_status, "CRITICAL_BLOCK")
        res_blocked = evaluate_spc_batch(csv_text, spec, gage_rr_result=bad_gage)
        self.assertEqual(res_blocked.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res_blocked.capability_summary.capability_classification, "invalid_measurement_system")
        self.assertIn("spc_msa_gage_rr_blocked", {f["code"] for f in res_blocked.findings})

        # Marginal Gage R&R (10-30% tolerance)
        marginal_gage = evaluate_gage_rr(
            {
                "OpA": [[10.000, 10.006], [10.020, 10.026], [10.040, 10.046], [10.060, 10.066], [10.080, 10.086]],
                "OpB": [[10.001, 10.007], [10.021, 10.027], [10.041, 10.047], [10.061, 10.067], [10.081, 10.087]],
            },
            parameter_name="burr_height_mm",
            unit="mm",
            tolerance=0.20,
            acceptance_basis="tolerance",
        )
        self.assertEqual(marginal_gage.gate_status, "REVIEW_REQUIRED")
        res_marginal = evaluate_spc_batch(csv_text, spec, gage_rr_result=marginal_gage)
        self.assertEqual(res_marginal.capability_summary.capability_classification, "provisional_measurement_uncertainty")
        self.assertIn("spc_msa_gage_rr_marginal", {f["code"] for f in res_marginal.findings})


class TestStage7WorkstreamD_E_Commissioning(unittest.TestCase):
    """7D & 7E: Universal SHA-256 verification, verification states, mandatory requested_by_id."""

    def test_09_universal_raw_content_sha256_detects_tampered_spec_and_cal(self):
        clean_reg = evaluate_commissioning_packet(_make_authenticated_packet())
        self.assertEqual(clean_reg.gate_status, "PASS")
        self.assertEqual(clean_reg.artifact_verification_states["SPEC-BL-007"], "ENGINEERING_VALIDATED_UNAUTHENTICATED_SOURCE")
        self.assertEqual(clean_reg.artifact_verification_states["CAL-GAUGE-042"], "ENGINEERING_VALIDATED_UNAUTHENTICATED_SOURCE")
        auth_reg = evaluate_commissioning_packet(_make_authenticated_packet(), source_verifier=lambda _a: True)
        self.assertEqual(auth_reg.artifact_verification_states["SPEC-BL-007"], "ENGINEERING_VALIDATED")
        self.assertIn("SPEC-BL-007", clean_reg.verified_artifact_ids)
        self.assertIn("CAL-GAUGE-042", clean_reg.verified_artifact_ids)

        tampered_pkt = _make_authenticated_packet(
            spec_content="SPEC-REV-C|BURR_MAX=0.99mm-TAMPERED",
            spec_sha_override=_sha256("SPEC-REV-C|BURR_MAX=0.05mm"),
        )
        tampered_reg = evaluate_commissioning_packet(tampered_pkt)
        self.assertEqual(tampered_reg.gate_status, "CRITICAL_BLOCK")
        self.assertIn("commissioning_evidence_integrity_mismatch", {a.finding_code for a in tampered_reg.actions})
        self.assertEqual(tampered_reg.artifact_verification_states["SPEC-BL-007"], "FAILED_VERIFICATION")
        self.assertNotIn("SPEC-BL-007", tampered_reg.verified_artifact_ids)
        self.assertIn("CAL-GAUGE-042", tampered_reg.verified_artifact_ids)

    def test_10_mandatory_requested_by_id_and_case_insensitive_sod(self):
        reg = evaluate_commissioning_packet(_make_authenticated_packet())

        with self.assertRaises(TypeError):
            record_human_signoff(
                reg,
                approver_id="eng_priya",
                approver_role="Quality Engineering Manager",
                timestamp="2026-12-20T10:00:00Z",
                decision="APPROVED",
                evidence_refs=("SPEC-BL-007",),
            )  # type: ignore[call-arg]

        with self.assertRaises(ValueError):
            record_human_signoff(
                reg,
                approver_id="eng_priya",
                approver_role="Quality Engineering Manager",
                requested_by_id="   ",
                timestamp="2026-12-20T10:00:00Z",
                decision="APPROVED",
                evidence_refs=("SPEC-BL-007",),
            )

        with self.assertRaises(PermissionError):
            record_human_signoff(
                reg,
                approver_id="Eng_Alex",
                approver_role="Quality Engineering Manager",
                requested_by_id="eng_alex",
                timestamp="2026-12-20T10:00:00Z",
                decision="APPROVED",
                evidence_refs=("SPEC-BL-007",),
            )


class TestStage7WorkstreamF_EvidenceGraph(unittest.TestCase):
    """7F: Full transitive upstream lineage and downstream impact traversal."""

    def test_11_transitive_upstream_lineage_from_conclusion_to_artifacts_and_part(self):
        packet = _make_authenticated_packet()
        reg = evaluate_commissioning_packet(packet)
        signed = record_human_signoff(
            reg,
            approver_id="eng_priya",
            approver_role="Quality Engineering Manager",
            requested_by_id="eng_alex",
            timestamp="2026-12-20T10:30:00Z",
            decision="APPROVED",
            evidence_refs=("SPEC-BL-007", "CAL-GAUGE-042"),
        )
        orchestrated = CommissioningOrchestrator(DeterministicGroundedMockProvider()).review(signed)
        graph = build_engineering_evidence_graph(
            packet,
            signed,
            orchestrated_review=orchestrated,
        )
        ai_node = f"ai_review:{signed.source_run_id}"
        explanation = explain_conclusion(graph, ai_node)
        upstream_ids = {node["node_id"] for node in explanation["transitive_upstream_lineage"]}
        self.assertIn(f"run:{signed.source_run_id}", upstream_ids)
        self.assertIn("artifact:SPEC-BL-007", upstream_ids)
        self.assertIn("artifact:CAL-GAUGE-042", upstream_ids)
        self.assertIn("asset:PRESS-BL-07", upstream_ids)
        self.assertIn("part:PART-EV-900", upstream_ids)
        self.assertGreater(len(explanation["upstream_lineage_paths"]), 0)

        art_exp = explain_conclusion(graph, "artifact:SPEC-BL-007")
        downstream_ids = {node["node_id"] for node in art_exp["transitive_downstream_impact"]}
        self.assertIn(f"run:{signed.source_run_id}", downstream_ids)
        self.assertIn(ai_node, downstream_ids)


class TestStage7WorkstreamG_AuditLedgerAnchor(unittest.TestCase):
    """7G: External HMAC-SHA256 anchor checkpoints defeating full-chain rewrites."""

    def test_12_hmac_anchor_verifies_valid_and_detects_full_chain_rewrite_and_truncation(self):
        secret = "kms-stamping-audit-key-2026"
        digest_a = _sha256("cpk=1.62|gate=PASS")
        digest_b = _sha256("decision=APPROVED|approver=eng_priya")
        digest_forged = _sha256("cpk=9.99|gate=PASS-FORGED")

        ledger = AuditLedger()
        ledger.append(
            timestamp_utc="2026-12-20T09:00:00Z",
            event_type="commissioning_evaluation",
            source_run_id="PKT-STAGE7-001",
            actor_id="deterministic_engine",
            gate_status="PASS",
            payload_digest_sha256=digest_a,
            summary="Clean SPC buyoff evaluation.",
        )
        ledger.append(
            timestamp_utc="2026-12-20T09:15:00Z",
            event_type="human_signoff",
            source_run_id="PKT-STAGE7-001",
            actor_id="eng_priya",
            gate_status="PASS",
            payload_digest_sha256=digest_b,
            summary="Approved by Quality Engineering Manager.",
        )
        checkpoint = create_hmac_anchor_checkpoint(
            ledger,
            anchor_id="ANCHOR-2026-12-20-01",
            secret_key=secret,
            anchored_at_utc="2026-12-20T09:20:00Z",
        )

        # Valid ledger passes external anchor verification
        valid_report = verify_ledger_against_anchor(ledger.entries, checkpoint, secret_key=secret)
        self.assertTrue(valid_report.valid)

        # Attacker performs a FULL-CHAIN LOCAL REWRITE (recomputing every SHA-256 hash cleanly!)
        forged_ledger = AuditLedger()
        forged_ledger.append(
            timestamp_utc="2026-12-20T09:00:00Z",
            event_type="commissioning_evaluation",
            source_run_id="PKT-STAGE7-001",
            actor_id="deterministic_engine",
            gate_status="PASS",
            payload_digest_sha256=digest_forged,
            summary="Altered payload digest.",
        )
        forged_ledger.append(
            timestamp_utc="2026-12-20T09:15:00Z",
            event_type="human_signoff",
            source_run_id="PKT-STAGE7-001",
            actor_id="eng_priya",
            gate_status="PASS",
            payload_digest_sha256=digest_b,
            summary="Approved by Quality Engineering Manager.",
        )
        # Internal chain check alone passes on a full rewrite:
        self.assertTrue(verify_ledger_integrity(forged_ledger.entries).valid)
        # External HMAC anchor CATCHES the full-chain rewrite:
        forged_report = verify_ledger_against_anchor(forged_ledger.entries, checkpoint, secret_key=secret)
        self.assertFalse(forged_report.valid)
        self.assertIn("rewrite", " ".join(forged_report.violations).lower())

        # Truncation detection: removing the second entry fails anchor verification
        truncated_report = verify_ledger_against_anchor(ledger.entries[:1], checkpoint, secret_key=secret)
        self.assertFalse(truncated_report.valid)
        self.assertIn("truncat", " ".join(truncated_report.violations).lower())

        # Wrong HMAC key detection
        wrong_key_report = verify_ledger_against_anchor(ledger.entries, checkpoint, secret_key="wrong-key")
        self.assertFalse(wrong_key_report.valid)


class _PermanentFailureProvider(LLMProvider):
    provider_name = "mock_permanent_fail"

    def __init__(self, exc: LLMProviderError):
        super().__init__(ProviderConfig(provider_name="mock_permanent_fail", model_name="test-model"))
        self.exc = exc
        self.calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        raise self.exc


class _ThreadSafeCountingProvider(LLMProvider):
    provider_name = "mock_concurrent_ok"

    def __init__(self):
        super().__init__(ProviderConfig(provider_name="mock_concurrent_ok", model_name="test-model"))
        self._lock = threading.Lock()
        self.calls = 0

    def generate(self, request: LLMRequest) -> LLMResponse:
        with self._lock:
            self.calls += 1
        return LLMResponse(
            provider_name=self.provider_name,
            model_name="test-model",
            raw_text='{"ok": true}',
            parsed_json={"ok": True},
        )


class TestStage7WorkstreamH_ProviderResilience(unittest.TestCase):
    """7H: Permanent vs transient error classification and thread-safe circuit breaker."""

    def test_13_permanent_errors_fail_immediately_without_retries(self):
        self.assertFalse(is_transient_provider_error(LLMProviderError("HTTP 401 Unauthorized")))
        self.assertFalse(is_transient_provider_error(LLMProviderError("Missing API key")))
        self.assertFalse(is_transient_provider_error(LLMProviderError("Explicit permanent", is_transient=False)))
        self.assertTrue(is_transient_provider_error(LLMProviderError("HTTP 429 rate limit exceeded")))
        self.assertTrue(is_transient_provider_error(LLMProviderError("Connection timeout")))

        inner = _PermanentFailureProvider(LLMProviderError("HTTP 401 Unauthorized: invalid API key"))
        resilient = ResilientLLMProvider(
            inner,
            policy=ResiliencePolicy(max_retries=3, base_backoff_s=0.0),
            sleep_fn=lambda _: None,
        )
        req = LLMRequest(role="specialist", system_prompt="sys", user_prompt="usr")
        with self.assertRaises(LLMProviderError):
            resilient.generate(req)
        self.assertEqual(inner.calls, 1)
        snap = resilient.telemetry()
        self.assertEqual(snap.retried_attempts, 0)
        self.assertEqual(snap.permanent_failures, 1)
        self.assertEqual(snap.failed_calls, 1)

    def test_14_concurrent_multithreaded_calls_preserve_exact_telemetry(self):
        inner = _ThreadSafeCountingProvider()
        resilient = ResilientLLMProvider(
            inner,
            policy=ResiliencePolicy(max_retries=1, base_backoff_s=0.0),
            sleep_fn=lambda _: None,
        )
        req = LLMRequest(role="specialist", system_prompt="sys", user_prompt="usr")
        n_calls = 40

        def _worker(_: int) -> str:
            return resilient.generate(req).raw_text

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(_worker, range(n_calls)))

        self.assertEqual(len(results), n_calls)
        snap = resilient.telemetry()
        self.assertEqual(snap.total_calls, n_calls)
        self.assertEqual(snap.successful_calls, n_calls)
        self.assertEqual(snap.failed_calls, 0)
        self.assertEqual(snap.circuit_state, "CLOSED")


if __name__ == "__main__":
    unittest.main()
