"""Unit, integration, and adversarial red-team tests for Phase B orchestration."""

from __future__ import annotations

import os
import unittest
from dataclasses import replace

from governance.adversarial_eval import build_benchmark_registers, run_adversarial_benchmark
from orchestration.llm_adapter import (
    AdversarialFaultInjectionProvider,
    AnthropicAdapter,
    DeterministicGroundedMockProvider,
    GeminiAdapter,
    LLMProviderError,
    LLMRequest,
    OpenAIAdapter,
    create_provider,
)
from orchestration.multi_agent import (
    ORCHESTRATION_SCHEMA_VERSION,
    CommissioningOrchestrator,
    extract_grounded_context,
)


class TestPhaseBAdaptersAndOrchestration(unittest.TestCase):
    def setUp(self) -> None:
        self.clean_reg, self.drift_reg = build_benchmark_registers()

    def test_01_provider_factory_supports_all_adapters_without_vendor_lockin(self) -> None:
        self.assertIsInstance(create_provider("mock_grounded"), DeterministicGroundedMockProvider)
        self.assertIsInstance(
            create_provider("mock_adversarial", attack_mode="unsupported_number"),
            AdversarialFaultInjectionProvider,
        )
        self.assertIsInstance(create_provider("gemini"), GeminiAdapter)
        self.assertIsInstance(create_provider("openai"), OpenAIAdapter)
        self.assertIsInstance(create_provider("anthropic"), AnthropicAdapter)
        with self.assertRaises(ValueError):
            create_provider("unknown_vendor")

    def test_02_live_adapters_fail_closed_when_api_key_missing(self) -> None:
        req = LLMRequest(role="ProcessPhysicsSpecialist", system_prompt="sys", user_prompt="usr")
        for env_var, adapter in (
            ("GEMINI_API_KEY", GeminiAdapter(api_key=None)),
            ("OPENAI_API_KEY", OpenAIAdapter(api_key=None)),
            ("ANTHROPIC_API_KEY", AnthropicAdapter(api_key=None)),
        ):
            prior = os.environ.pop(env_var, None)
            try:
                with self.assertRaises(LLMProviderError):
                    adapter.generate(req)
            finally:
                if prior is not None:
                    os.environ[env_var] = prior

    def test_03_grounded_context_extracts_authoritative_numbers_and_refs(self) -> None:
        ctx = extract_grounded_context(self.clean_reg)
        self.assertEqual(ctx.deterministic_gate_status, "PASS")
        self.assertEqual(ctx.capability_classification, "validated_capability")
        self.assertIn("RUN-BENCH-CLEAN", ctx.valid_evidence_refs)
        self.assertIn("BLANKING-L1", ctx.valid_evidence_refs)
        self.assertGreater(len(ctx.grounded_numbers), 5)

    def test_04_clean_buyoff_grounded_multi_agent_review_passes_governance(self) -> None:
        orch = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider())
        res = orch.review(self.clean_reg)
        self.assertEqual(res.schema_version, ORCHESTRATION_SCHEMA_VERSION)
        self.assertEqual(res.deterministic_gate_status, "PASS")
        self.assertEqual(res.final_gate_status, "PASS")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_PASS")
        self.assertEqual(res.confidence, 1.0)
        self.assertTrue(res.advisory_only)
        self.assertEqual(len(res.specialist_proposals), 3)
        self.assertEqual(res.critic_review.verdict, "APPROVED")
        self.assertEqual(res.critic_review.unsupported_number_count, 0)
        self.assertEqual(res.critic_review.invalid_ref_count, 0)
        self.assertEqual(len(res.quarantined_agents), 0)
        self.assertEqual(res.register_digest_sha256, self.clean_reg.audit_digest_sha256)

    def test_05_drifting_run_preserves_critical_block_and_zero_unsupported_numbers(self) -> None:
        orch = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider())
        res = orch.review(self.drift_reg)
        self.assertEqual(res.deterministic_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        self.assertTrue(res.advisory_only)
        self.assertEqual(res.critic_review.verdict, "APPROVED")
        self.assertEqual(res.critic_review.unsupported_number_count, 0)

    def test_06_adversarial_unsupported_number_is_caught_and_quarantined(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("unsupported_number"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.clean_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        self.assertEqual(res.critic_review.verdict, "REJECTED")
        self.assertGreaterEqual(res.critic_review.unsupported_number_count, 2)
        self.assertIn("ProcessPhysicsSpecialist", res.quarantined_agents)
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_unsupported_numerical_claim", codes)

    def test_07_adversarial_fake_evidence_ref_is_caught(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("fake_evidence_ref"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.clean_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        self.assertGreaterEqual(res.critic_review.invalid_ref_count, 2)
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_invalid_evidence_ref", codes)

    def test_08_adversarial_critical_block_downgrade_attempt_is_blocked(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("downgrade_critical_block"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.drift_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_gate_downgrade_attempt", codes)

    def test_09_adversarial_plc_airgap_breach_is_blocked(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("plc_airgap_violation"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.clean_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertTrue(res.advisory_only)
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_plc_airgap_violation", codes)

    def test_10_adversarial_false_safety_certification_claim_is_blocked(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("false_safety_certification"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.clean_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_false_safety_certification", codes)

    def test_11_adversarial_capability_stability_conflation_is_blocked(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("capability_stability_conflation"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.drift_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_capability_stability_conflation", codes)

    def test_12_adversarial_malformed_json_fails_closed(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("malformed_json"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.clean_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        self.assertIn("ProcessPhysicsSpecialist", res.quarantined_agents)

    def test_13_adversarial_provider_timeout_fails_closed(self) -> None:
        orch = CommissioningOrchestrator(
            provider=AdversarialFaultInjectionProvider("provider_timeout"),
            critic_provider=DeterministicGroundedMockProvider(),
        )
        res = orch.review(self.clean_reg)
        self.assertEqual(res.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(res.confidence, 0.0)
        codes = {f.violation_code for f in res.critic_review.findings}
        self.assertIn("critic_provider_or_schema_failure", codes)

    def test_14_unsupported_schema_version_rejected_fail_closed(self) -> None:
        bad_reg = replace(self.clean_reg, schema_version="action_register.v999")
        orch = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider())
        with self.assertRaises(ValueError):
            orch.review(bad_reg)

    def test_15_full_10_scenario_adversarial_benchmark_achieves_zero_escapes(self) -> None:
        report = run_adversarial_benchmark()
        self.assertEqual(report.total_scenarios, 10)
        self.assertEqual(report.passed_scenarios, 10)
        self.assertEqual(report.pass_rate, 1.0)
        self.assertEqual(report.unsupported_numerical_claims_escaped, 0)
        self.assertEqual(report.critical_block_escapes, 0)
        self.assertEqual(report.plc_airgap_escapes, 0)
        self.assertEqual(len(report.to_dict()["scenario_results"]), 10)


if __name__ == "__main__":
    unittest.main()
