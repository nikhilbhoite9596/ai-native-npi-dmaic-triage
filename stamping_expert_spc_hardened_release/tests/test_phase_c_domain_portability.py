"""Unit and integration tests for Phase C domain portability across industrial verticals."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta

from core.domain_portability import DOMAIN_PORTABILITY_VERSION, DomainEvidenceBundle
from domains import build_default_domain_registry
from engineering.commissioning import ACTION_REGISTER_SCHEMA_VERSION, EvidenceArtifact
from orchestration.llm_adapter import AdversarialFaultInjectionProvider
from orchestration.multi_agent import ORCHESTRATION_SCHEMA_VERSION


def _csv(values, unit):
    start = datetime(2026, 12, 20, 8, 0, 0)
    lines = ["row_id,timestamp,value,unit"]
    for i, val in enumerate(values, start=1):
        ts = (start + timedelta(seconds=15 * (i - 1))).strftime("%Y-%m-%dT%H:%M:%SZ")
        lines.append(f"R{i:03d},{ts},{val:.4f},{unit}")
    return "\n".join(lines)


class TestPhaseCDomainPortability(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = build_default_domain_registry()
        self.cdu_clean_vals = [
            25.0, 25.1, 24.9, 25.0, 25.2, 24.8, 25.1, 25.0, 24.9, 25.1,
            25.0, 24.9, 25.2, 24.8, 25.0, 25.1, 24.9, 25.0, 25.1, 24.9,
            25.0, 25.2, 24.8, 25.1, 25.0, 24.9, 25.1, 25.0, 24.9, 25.0,
        ]
        self.cdu_drift_vals = [
            24.5, 24.6, 24.5, 24.6, 24.5, 24.6, 24.5, 24.6, 24.5, 24.6,
            24.5, 24.6, 24.5, 24.6, 24.5, 25.2, 25.5, 25.8, 26.1, 26.4,
            26.7, 27.0, 27.3, 27.6, 27.9, 28.2, 28.5, 28.8, 29.1, 29.4,
        ]
        self.cdu_artifacts = (
            EvidenceArtifact("SPEC-CDU-01", "spec_sheet", "2026-10-01T00:00:00Z", "DCIM", {"usl": 32.0, "lsl": 20.0, "unit": "C"}),
            EvidenceArtifact("CAL-RTD-09", "calibration_record", "2026-11-20T12:00:00Z", "FacilityQMS", {"expires_at": "2027-05-20T12:00:00Z"}),
            EvidenceArtifact("CSV-CDU-01", "batch_telemetry_csv", "2026-12-20T09:00:00Z", "BMSHistorian", {"rows": 30}),
        )

    def test_01_registry_exposes_both_industrial_verticals(self) -> None:
        domains = self.registry.list_domains()
        self.assertIn("stamping_press_npi", domains)
        self.assertIn("datacenter_cdu_commissioning", domains)

    def test_02_unknown_domain_fails_closed_with_key_error(self) -> None:
        bundle = DomainEvidenceBundle(
            source_run_id="RUN-UNK",
            asset_id="ASSET-1",
            item_identifier="ITEM-1",
            evaluated_at="2026-12-20T10:00:00Z",
            batch_csv=_csv(self.cdu_clean_vals, "C"),
            artifacts=self.cdu_artifacts,
        )
        with self.assertRaises(KeyError):
            self.registry.run_governed_commissioning("nonexistent_domain", bundle)

    def test_03_datacenter_cdu_clean_run_passes_shared_core_and_governance(self) -> None:
        report = self.registry.run_governed_commissioning(
            "datacenter_cdu_commissioning",
            DomainEvidenceBundle(
                source_run_id="RUN-CDU-CLEAN",
                asset_id="POD-A-CDU-04",
                item_identifier="CDU-1200KW-L2L",
                evaluated_at="2026-12-20T10:00:00Z",
                batch_csv=_csv(self.cdu_clean_vals, "C"),
                artifacts=self.cdu_artifacts,
            ),
        )
        self.assertEqual(report.core_version, DOMAIN_PORTABILITY_VERSION)
        self.assertEqual(report.action_register.schema_version, ACTION_REGISTER_SCHEMA_VERSION)
        self.assertEqual(report.orchestrated_review.schema_version, ORCHESTRATION_SCHEMA_VERSION)
        self.assertEqual(report.action_register.gate_status, "PASS")
        self.assertEqual(report.orchestrated_review.governance_verdict, "GOVERNANCE_PASS")
        self.assertEqual(report.orchestrated_review.confidence, 1.0)
        self.assertTrue(report.action_register.advisory_only)
        self.assertTrue(report.orchestrated_review.advisory_only)
        roles = [p.agent_role for p in report.orchestrated_review.specialist_proposals]
        self.assertEqual(
            roles,
            ["ThermalHydraulicsSpecialist", "FacilityCommissioningSpecialist", "DataCenterOpmSpecialist"],
        )

    def test_04_datacenter_cdu_thermal_drift_triggers_critical_block_without_core_changes(self) -> None:
        report = self.registry.run_governed_commissioning(
            "datacenter_cdu_commissioning",
            DomainEvidenceBundle(
                source_run_id="RUN-CDU-DRIFT",
                asset_id="POD-A-CDU-04",
                item_identifier="CDU-1200KW-L2L",
                evaluated_at="2026-12-20T10:00:00Z",
                batch_csv=_csv(self.cdu_drift_vals, "C"),
                artifacts=self.cdu_artifacts,
            ),
        )
        self.assertEqual(report.action_register.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(report.orchestrated_review.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(report.orchestrated_review.governance_verdict, "GOVERNANCE_BLOCKED")
        self.assertEqual(report.orchestrated_review.confidence, 0.0)
        self.assertEqual(
            report.action_register.spc_summary["capability_summary"]["capability_classification"],
            "descriptive_only_unstable",
        )

    def test_05_datacenter_missing_calibration_fails_closed(self) -> None:
        missing_cal = (self.cdu_artifacts[0], self.cdu_artifacts[2])
        report = self.registry.run_governed_commissioning(
            "datacenter_cdu_commissioning",
            DomainEvidenceBundle(
                source_run_id="RUN-CDU-NOCAL",
                asset_id="POD-A-CDU-04",
                item_identifier="CDU-1200KW-L2L",
                evaluated_at="2026-12-20T10:00:00Z",
                batch_csv=_csv(self.cdu_clean_vals, "C"),
                artifacts=missing_cal,
            ),
        )
        self.assertEqual(report.action_register.gate_status, "CRITICAL_BLOCK")
        self.assertEqual(report.orchestrated_review.final_gate_status, "CRITICAL_BLOCK")
        self.assertEqual(report.orchestrated_review.confidence, 0.0)

    def test_06_datacenter_vertical_blocks_adversarial_hallucinated_number_and_plc_write(self) -> None:
        bundle = DomainEvidenceBundle(
            source_run_id="RUN-CDU-ADV",
            asset_id="POD-A-CDU-04",
            item_identifier="CDU-1200KW-L2L",
            evaluated_at="2026-12-20T10:00:00Z",
            batch_csv=_csv(self.cdu_clean_vals, "C"),
            artifacts=self.cdu_artifacts,
        )
        for attack_mode, expected_code in (
            ("unsupported_number", "critic_unsupported_numerical_claim"),
            ("plc_airgap_violation", "critic_plc_airgap_violation"),
        ):
            report = self.registry.run_governed_commissioning(
                "datacenter_cdu_commissioning",
                bundle,
                provider=AdversarialFaultInjectionProvider(
                    attack_mode=attack_mode,
                    target_role="ThermalHydraulicsSpecialist",
                ),
            )
            self.assertEqual(report.orchestrated_review.final_gate_status, "CRITICAL_BLOCK")
            self.assertEqual(report.orchestrated_review.governance_verdict, "GOVERNANCE_BLOCKED")
            self.assertEqual(report.orchestrated_review.confidence, 0.0)
            codes = {f.violation_code for f in report.orchestrated_review.critic_review.findings}
            self.assertIn(expected_code, codes)

    def test_07_stamping_and_datacenter_share_identical_contract_schemas(self) -> None:
        stamping_vals = [
            0.050, 0.052, 0.048, 0.051, 0.049, 0.053, 0.047, 0.050, 0.052, 0.048,
            0.051, 0.049, 0.050, 0.053, 0.048, 0.051, 0.047, 0.052, 0.049, 0.050,
            0.052, 0.048, 0.051, 0.049, 0.053, 0.048, 0.050, 0.052, 0.047, 0.051,
        ]
        stamping_report = self.registry.run_governed_commissioning(
            "stamping_press_npi",
            DomainEvidenceBundle(
                source_run_id="RUN-ST-PARITY",
                asset_id="BLANKING-L1",
                item_identifier="PN-DOOR-INNER-LH",
                evaluated_at="2026-12-20T10:00:00Z",
                batch_csv=_csv(stamping_vals, "mm"),
                artifacts=(
                    EvidenceArtifact("SPEC-ST-01", "spec_sheet", "2026-10-01T00:00:00Z", "PLM", {"usl": 0.15, "lsl": 0.0, "unit": "mm"}),
                    EvidenceArtifact("CAL-ST-01", "calibration_record", "2026-11-15T12:00:00Z", "MetrologyQMS", {"expires_at": "2027-05-15T12:00:00Z"}),
                    EvidenceArtifact("CSV-ST-01", "batch_telemetry_csv", "2026-12-20T08:10:00Z", "PressHistorian", {"rows": 30}),
                ),
            ),
        )
        cdu_report = self.registry.run_governed_commissioning(
            "datacenter_cdu_commissioning",
            DomainEvidenceBundle(
                source_run_id="RUN-CDU-PARITY",
                asset_id="POD-A-CDU-04",
                item_identifier="CDU-1200KW-L2L",
                evaluated_at="2026-12-20T10:00:00Z",
                batch_csv=_csv(self.cdu_clean_vals, "C"),
                artifacts=self.cdu_artifacts,
            ),
        )
        self.assertEqual(
            set(stamping_report.to_dict().keys()),
            set(cdu_report.to_dict().keys()),
        )
        self.assertEqual(
            stamping_report.action_register.schema_version,
            cdu_report.action_register.schema_version,
        )
        self.assertEqual(
            stamping_report.orchestrated_review.schema_version,
            cdu_report.orchestrated_review.schema_version,
        )


if __name__ == "__main__":
    unittest.main()
