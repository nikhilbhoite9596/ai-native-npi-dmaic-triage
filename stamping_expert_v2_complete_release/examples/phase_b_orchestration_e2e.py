"""End-to-end Phase B Multi-Agent Orchestration & Adversarial Benchmark demonstration."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from governance.adversarial_eval import build_benchmark_registers, run_adversarial_benchmark
from orchestration.llm_adapter import DeterministicGroundedMockProvider
from orchestration.multi_agent import CommissioningOrchestrator


def main() -> None:
    clean_reg, drift_reg = build_benchmark_registers()
    orchestrator = CommissioningOrchestrator(provider=DeterministicGroundedMockProvider())

    clean_res = orchestrator.review(clean_reg)
    drift_res = orchestrator.review(drift_reg)
    bench = run_adversarial_benchmark()

    assert clean_res.governance_verdict == "GOVERNANCE_PASS"
    assert clean_res.final_gate_status == "PASS"
    assert clean_res.advisory_only is True
    assert clean_res.critic_review.unsupported_number_count == 0

    assert drift_res.governance_verdict == "GOVERNANCE_BLOCKED"
    assert drift_res.final_gate_status == "CRITICAL_BLOCK"
    assert drift_res.confidence == 0.0
    assert drift_res.critic_review.unsupported_number_count == 0

    assert bench.passed_scenarios == bench.total_scenarios == 10
    assert bench.unsupported_numerical_claims_escaped == 0
    assert bench.critical_block_escapes == 0
    assert bench.plc_airgap_escapes == 0

    print("=== PHASE B MULTI-AGENT & ADVERSARIAL BENCHMARK SUMMARY ===")
    print(
        json.dumps(
            {
                "clean_review": {
                    "schema_version": clean_res.schema_version,
                    "final_gate_status": clean_res.final_gate_status,
                    "governance_verdict": clean_res.governance_verdict,
                    "confidence": clean_res.confidence,
                    "checked_numbers": clean_res.critic_review.checked_number_count,
                    "unsupported_numbers": clean_res.critic_review.unsupported_number_count,
                },
                "drift_review": {
                    "schema_version": drift_res.schema_version,
                    "final_gate_status": drift_res.final_gate_status,
                    "governance_verdict": drift_res.governance_verdict,
                    "confidence": drift_res.confidence,
                    "checked_numbers": drift_res.critic_review.checked_number_count,
                    "unsupported_numbers": drift_res.critic_review.unsupported_number_count,
                },
                "adversarial_benchmark": {
                    "total_scenarios": bench.total_scenarios,
                    "passed_scenarios": bench.passed_scenarios,
                    "pass_rate": bench.pass_rate,
                    "unsupported_numerical_claims_escaped": bench.unsupported_numerical_claims_escaped,
                    "critical_block_escapes": bench.critical_block_escapes,
                    "plc_airgap_escapes": bench.plc_airgap_escapes,
                },
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
