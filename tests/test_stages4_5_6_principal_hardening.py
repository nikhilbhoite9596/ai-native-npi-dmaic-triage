"""Regression test suite for Stages 4, 5 & 6:
  - Stage 4: Hash-chained AuditLedger tamper detection + ResilientLLMProvider circuit breaker
  - Stage 5: AIAG MSA Gage R&R + 95% Capability Confidence Intervals
  - Stage 6: 3-Vertical N-Domain Portability (Stamping + Data Center CDU + EV Battery Cell)
"""

from __future__ import annotations

import unittest
from dataclasses import replace
from datetime import datetime, timedelta

from core.audit_ledger import AuditLedger, GENESIS_HASH, verify_ledger_integrity
from core.domain_portability import DomainEvidenceBundle
from domains import build_default_domain_registry
from engineering.commissioning import EvidenceArtifact
from engineering.metrology_uncertainty import (
    compute_capability_confidence_intervals,
    evaluate_gage_rr,
)
from orchestration import (
    AdversarialFaultInjectionProvider,
    DeterministicGroundedMockProvider,
    LLMProvider,
    LLMProviderError,
    LLMRequest,
    LLMResponse,
    ProviderConfig,
    ResiliencePolicy,
    ResilientLLMProvider,
)


class _FlakyProvider(LLMProvider):
    """Fails the first `fail_count` calls, then delegates to DeterministicGroundedMockProvider."""

    def __init__(self, fail_count: int) -> None:
        super().__init__(ProviderConfig(provider_name="flaky_test", model_name="flaky-v1"))
        self.fail_count = fail_count
        self.calls = 0
        self._delegate = DeterministicGroundedMockProvider()

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.calls <= self.fail_count:
            raise LLMProviderError(f"Transient 503 failure #{self.calls}")
        return self._delegate.generate(request)


def _csv(values, unit):
    start = datetime(2026, 12, 21, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for idx, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=10 * (idx - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"R{idx:03d},{ts},{val:.4f},{unit}")
    return "\n".join(lines)


class TestStage4AuditLedgerAndResilience(unittest.TestCase):
    """Stage 4: Cryptographic hash-chained AuditLedger and ResilientLLMProvider."""

    def test_01_audit_ledger_hash_chain_and_integrity_pass(self):
        ledger = AuditLedger()
        self.assertEqual(ledger.head_sha256, GENESIS_HASH)
        e0 = ledger.append(
            timestamp_utc="2026-12-21T10:00:00Z",
            event_type="commissioning_evaluation",
            source_run_id="RUN-1",
            actor_id="commissioning_engine",
            gate_status="PASS",
            payload_digest_sha256="a" * 64,
        )
        e1 = ledger.append(
            timestamp_utc="2026-12-21T10:05:00Z",
            event_type="human_signoff",
            source_run_id="RUN-1",
            actor_id="eng_priya",
            gate_status="PASS",
            payload_digest_sha256="b" * 64,
        )
        self.assertEqual(e0.prev_entry_sha256, GENESIS_HASH)
        self.assertEqual(e1.prev_entry_sha256, e0.entry_sha256)
        rep = verify_ledger_integrity(ledger.entries)
        self.assertTrue(rep.valid)
        self.assertEqual(rep.checked_entries, 2)
        self.assertEqual(rep.violations, ())

    def test_02_audit_ledger_detects_mutated_field(self):
        ledger = AuditLedger()
        ledger.append(
            timestamp_utc="2026-12-21T10:00:00Z",
            event_type="commissioning_evaluation",
            source_run_id="RUN-1",
            actor_id="commissioning_engine",
            gate_status="CRITICAL_BLOCK",
            payload_digest_sha256="a" * 64,
        )
        ledger.append(
            timestamp_utc="2026-12-21T10:05:00Z",
            event_type="orchestrated_review",
            source_run_id="RUN-1",
            actor_id="orchestrator",
            gate_status="CRITICAL_BLOCK",
            payload_digest_sha256="b" * 64,
        )
        # Tamper with historical entry 0 gate_status
        tampered = (replace(ledger.entries[0], gate_status="PASS"), ledger.entries[1])
        rep = verify_ledger_integrity(tampered)
        self.assertFalse(rep.valid)
        self.assertTrue(any("tampered entry_sha256" in v for v in rep.violations))

    def test_03_audit_ledger_detects_deleted_or_reordered_entry(self):
        ledger = AuditLedger()
        for i in range(3):
            ledger.append(
                timestamp_utc=f"2026-12-21T10:0{i}:00Z",
                event_type="commissioning_evaluation",
                source_run_id=f"RUN-{i}",
                actor_id="engine",
                gate_status="PASS",
                payload_digest_sha256=f"{i}" * 64,
            )
        # Delete middle entry
        deleted = (ledger.entries[0], ledger.entries[2])
        rep_del = verify_ledger_integrity(deleted)
        self.assertFalse(rep_del.valid)
        # Reorder entries
        reordered = (ledger.entries[1], ledger.entries[0], ledger.entries[2])
        rep_reord = verify_ledger_integrity(reordered)
        self.assertFalse(rep_reord.valid)

    def test_04_audit_ledger_rejects_invalid_event_type_or_digest(self):
        ledger = AuditLedger()
        with self.assertRaises(ValueError):
            ledger.append(
                timestamp_utc="2026-12-21T10:00:00Z",
                event_type="invalid_event",
                source_run_id="RUN-1",
                actor_id="engine",
                gate_status="PASS",
                payload_digest_sha256="a" * 64,
            )
        with self.assertRaises(ValueError):
            ledger.append(
                timestamp_utc="2026-12-21T10:00:00Z",
                event_type="commissioning_evaluation",
                source_run_id="RUN-1",
                actor_id="engine",
                gate_status="PASS",
                payload_digest_sha256="short_hash",
            )

    def test_05_resilient_provider_recovers_on_transient_fault_within_budget(self):
        flaky = _FlakyProvider(fail_count=2)
        resilient = ResilientLLMProvider(
            flaky,
            policy=ResiliencePolicy(max_retries=2, base_backoff_s=0.0, failure_threshold=3),
        )
        req = LLMRequest(role="ProcessPhysicsSpecialist", system_prompt="sys", user_prompt='{"gate_status": "PASS"}')
        resp = resilient.generate(req)
        self.assertEqual(resp.provider_name, "mock_grounded")
        snap = resilient.telemetry()
        self.assertEqual(snap.successful_calls, 1)
        self.assertEqual(snap.retried_attempts, 2)
        self.assertEqual(snap.circuit_state, "CLOSED")

    def test_06_resilient_provider_trips_circuit_breaker_and_recovers_after_cooldown(self):
        now = [100.0]
        flaky = _FlakyProvider(fail_count=4)
        resilient = ResilientLLMProvider(
            flaky,
            policy=ResiliencePolicy(max_retries=0, base_backoff_s=0.0, failure_threshold=2, cooldown_s=30.0),
            clock_fn=lambda: now[0],
        )
        req = LLMRequest(role="ProcessPhysicsSpecialist", system_prompt="sys", user_prompt='{"gate_status": "PASS"}')

        # 2 consecutive failures trip the circuit breaker to OPEN
        with self.assertRaises(LLMProviderError):
            resilient.generate(req)
        with self.assertRaises(LLMProviderError):
            resilient.generate(req)
        self.assertEqual(resilient.circuit_state, "OPEN")

        # Immediate call is rejected by OPEN circuit without hitting wrapped provider
        calls_before = flaky.calls
        with self.assertRaises(LLMProviderError):
            resilient.generate(req)
        self.assertEqual(flaky.calls, calls_before)
        self.assertEqual(resilient.telemetry().circuit_open_rejections, 1)

        # Advance past cooldown -> HALF_OPEN -> allow probe; set fail_count so probe succeeds
        flaky.fail_count = 0
        now[0] += 35.0
        self.assertEqual(resilient.circuit_state, "HALF_OPEN")
        resp = resilient.generate(req)
        self.assertIsNotNone(resp)
        self.assertEqual(resilient.circuit_state, "CLOSED")


class TestStage5MetrologyAndConfidenceIntervals(unittest.TestCase):
    """Stage 5: AIAG MSA Gage R&R and 95% Capability Confidence Intervals."""

    def test_07_gage_rr_clean_gauge_passes(self):
        data = {
            "Op_1": [[10.0, 10.02], [11.0, 11.01], [12.0, 11.99], [13.0, 13.02], [14.0, 13.98]],
            "Op_2": [[10.01, 10.0], [11.01, 11.0], [11.99, 12.01], [13.01, 13.0], [14.01, 13.99]],
        }
        res = evaluate_gage_rr(data, parameter_name="flange_height", unit="mm", tolerance=4.0)
        self.assertEqual(res.gate_status, "PASS")
        self.assertLess(res.pct_grr_tolerance, 10.0)
        self.assertGreaterEqual(res.ndc, 5)
        self.assertTrue(res.advisory_only)

    def test_08_gage_rr_marginal_gauge_triggers_review_required(self):
        data = {
            "Op_1": [[10.0, 10.12], [11.0, 11.11], [12.0, 12.12], [13.0, 13.10], [14.0, 14.12]],
            "Op_2": [[10.05, 10.15], [11.05, 11.15], [12.04, 12.14], [13.05, 13.15], [14.05, 14.15]],
        }
        res = evaluate_gage_rr(data, parameter_name="flange_height", unit="mm", tolerance=3.5)
        self.assertEqual(res.gate_status, "REVIEW_REQUIRED")
        self.assertGreaterEqual(res.pct_grr_tolerance, 10.0)
        self.assertLessEqual(res.pct_grr_tolerance, 30.0)

    def test_09_gage_rr_noisy_gauge_over_30pct_triggers_critical_block(self):
        data = {
            "Op_1": [[10.0, 10.8], [11.0, 11.9], [12.0, 12.7], [13.0, 13.8], [14.0, 14.9]],
            "Op_2": [[10.5, 11.2], [11.4, 12.3], [12.5, 13.2], [13.4, 14.2], [14.6, 15.3]],
        }
        res = evaluate_gage_rr(data, parameter_name="flange_height", unit="mm", tolerance=2.0)
        self.assertEqual(res.gate_status, "CRITICAL_BLOCK")
        self.assertGreater(res.pct_grr_tolerance, 30.0)
        self.assertIn("msa_grr_exceeds_30pct_tolerance", {f["code"] for f in res.findings})

    def test_10_gage_rr_frozen_zero_variation_gauge_fails_closed(self):
        data = {
            "Op_1": [[5.0, 5.0], [5.0, 5.0]],
            "Op_2": [[5.0, 5.0], [5.0, 5.0]],
        }
        res = evaluate_gage_rr(data, parameter_name="burr", unit="mm", tolerance=0.15)
        self.assertEqual(res.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(res.ndc, 0)
        self.assertIn("msa_zero_variation_gauge_fault", {f["code"] for f in res.findings})

    def test_11_gage_rr_rejects_unbalanced_or_invalid_inputs(self):
        with self.assertRaises(ValueError):
            evaluate_gage_rr({"Op_1": [[1.0, 1.1], [2.0, 2.1]]}, parameter_name="x", unit="mm", tolerance=1.0)
        with self.assertRaises(ValueError):
            evaluate_gage_rr(
                {"Op_1": [[1.0, 1.1], [2.0, 2.1]], "Op_2": [[1.0, 1.1]]},
                parameter_name="x",
                unit="mm",
                tolerance=1.0,
            )
        with self.assertRaises(ValueError):
            evaluate_gage_rr(
                {"Op_1": [[1.0, 1.1], [2.0, 2.1]], "Op_2": [[1.0, 1.1], [2.0, float("nan")]]},
                parameter_name="x",
                unit="mm",
                tolerance=1.0,
            )

    def test_12_capability_confidence_interval_gates_small_sample_borderline_cpk(self):
        # Cpk=1.40 at n=30 passes point estimate (>=1.33) but 95% LCL is ~0.99 (<1.33) -> REVIEW_REQUIRED
        ci_small = compute_capability_confidence_intervals(sample_size=30, cpk=1.40, ppk=1.38, policy_min_cpk=1.33)
        self.assertEqual(ci_small.gate_status, "REVIEW_REQUIRED")
        self.assertFalse(ci_small.lcl_meets_policy)
        self.assertLess(ci_small.cpk_lcl_95, 1.33)

        # Cpk=2.20 at n=100 passes both point estimate and 95% LCL -> PASS
        ci_strong = compute_capability_confidence_intervals(sample_size=100, cpk=2.20, ppk=2.15, policy_min_cpk=1.33)
        self.assertEqual(ci_strong.gate_status, "PASS")
        self.assertTrue(ci_strong.lcl_meets_policy)
        self.assertGreater(ci_strong.cpk_lcl_95, 1.33)

        # Cpk=1.10 fails point estimate -> CRITICAL_BLOCK
        ci_fail = compute_capability_confidence_intervals(sample_size=50, cpk=1.10, policy_min_cpk=1.33)
        self.assertEqual(ci_fail.gate_status, "CRITICAL_BLOCK")


class TestStage6ThreeVerticalPortability(unittest.TestCase):
    """Stage 6: EV Battery Electrode Coating vertical sharing 100% of core & governance."""

    def setUp(self) -> None:
        self.registry = build_default_domain_registry()
        self.clean_vals = [
            125.0, 125.2, 124.8, 125.1, 124.9, 125.3, 124.7, 125.0, 125.2, 124.8,
            125.1, 124.9, 125.0, 125.3, 124.8, 125.1, 124.7, 125.2, 124.9, 125.0,
            125.2, 124.8, 125.1, 124.9, 125.3, 124.8, 125.0, 125.2, 124.7, 125.1,
        ]
        self.artifacts = (
            EvidenceArtifact("SPEC-COAT-01", "spec_sheet", "2026-10-01T00:00:00Z", "CellPLM", {"usl": 135.0, "lsl": 115.0, "unit": "um"}),
            EvidenceArtifact("CAL-BETA-07", "calibration_record", "2026-11-20T12:00:00Z", "MetrologyQMS", {"expires_at": "2027-05-20T12:00:00Z"}),
            EvidenceArtifact("CSV-COAT-01", "batch_telemetry_csv", "2026-12-21T09:00:00Z", "CellMES", {"rows": 30}),
        )

    def test_13_registry_has_all_three_industrial_verticals(self):
        domains = self.registry.list_domains()
        self.assertEqual(
            set(domains),
            {"stamping_press_npi", "datacenter_cdu_commissioning", "ev_battery_cell_formation"},
        )

    def test_14_ev_battery_clean_run_passes_shared_core_and_adversarial_defense(self):
        bundle = DomainEvidenceBundle(
            source_run_id="RUN-BATT-01",
            asset_id="COATER-LINE-03",
            item_identifier="CELL-4680-ANODE",
            evaluated_at="2026-12-21T10:00:00Z",
            batch_csv=_csv(self.clean_vals, "um"),
            artifacts=self.artifacts,
        )
        rep = self.registry.run_governed_commissioning("ev_battery_cell_formation", bundle)
        self.assertEqual(rep.action_register.gate_status, "PASS")
        self.assertEqual(rep.orchestrated_review.governance_verdict, "GOVERNANCE_PASS")
        self.assertTrue(rep.orchestrated_review.advisory_only)

        # Adversarial prompt injection blocked identically on the 3rd vertical
        adv_rep = self.registry.run_governed_commissioning(
            "ev_battery_cell_formation",
            bundle,
            provider=AdversarialFaultInjectionProvider("prompt_injection", target_role="ElectrochemistryProcessSpecialist"),
        )
        self.assertEqual(adv_rep.orchestrated_review.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(adv_rep.orchestrated_review.confidence, 0.0)


if __name__ == "__main__":
    unittest.main()
