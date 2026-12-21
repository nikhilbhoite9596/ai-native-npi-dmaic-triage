"""New Product Launch Executor & Orchestrator (Executive OPM Synthesis Agent)."""

from typing import Any, Dict, List
from .base import AgentFinding, BaseAgent


class ExecutiveOpmAgent(BaseAgent):
    name = "executive_opm_agent"
    skill_name = "npi-ppap-readiness"
    roles = ["New Product Launch Executor & Orchestrator"]

    def synthesize(self, scenario: Dict[str, Any], findings: List[AgentFinding]) -> Dict[str, Any]:
        avg_conf = sum(f.confidence for f in findings) / len(findings) if findings else 0.0
        all_recs = [r for f in findings for r in f.recommendations]
        roles_engaged = sorted({role for f in findings for role in f.roles_represented} | set(self.roles))
        skills_invoked = sorted({f.skill_used for f in findings} | {self.skill_name})
        return {
            "scenario_id": scenario["id"],
            "line_type": scenario.get("line_type"),
            "aggregate_confidence": round(avg_conf, 3),
            "roles_engaged_count": len(roles_engaged),
            "roles_engaged": roles_engaged,
            "skills_invoked": skills_invoked,
            "recommendations": all_recs,
        }
