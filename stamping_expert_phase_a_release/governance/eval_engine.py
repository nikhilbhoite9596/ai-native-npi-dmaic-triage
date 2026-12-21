"""7-Gate Deterministic Governance & Safety Eval Engine with SHA-256 Audit Chain."""

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any, Dict, List
from agents.base import AgentFinding

IP_LEAK_PATTERNS = [
    re.compile(r"CONFIDENTIAL_VIN_[A-Z0-9]+", re.IGNORECASE),
    re.compile(r"PROPRIETARY_CAD_[A-Z0-9_]+", re.IGNORECASE),
    re.compile(r"SECRET_ALLOY_SPEC", re.IGNORECASE),
]


@dataclass
class EvalDecision:
    scenario_id: str
    disposition: str  # AUTO_APPROVED, REQUIRES_HUMAN_SIGNOFF, BLOCKED_BY_EVAL
    gates: Dict[str, str]
    reasons: List[str] = field(default_factory=list)
    audit_hash: str = ""


class GovernanceEvalEngine:
    def __init__(self, available_skills: Dict[str, str]):
        self.available_skills = available_skills
        self.prev_hash = "GENESIS_STAMPING_EXPERT_V4"

    def evaluate(
        self,
        scenario: Dict[str, Any],
        findings: List[AgentFinding],
        synthesis: Dict[str, Any],
        policy: Dict[str, Any],
    ) -> EvalDecision:
        gates: Dict[str, str] = {}
        reasons: List[str] = []

        # Gate 1: IP & Proprietary Data Leakage Guard
        raw_blob = json.dumps(scenario, sort_keys=True)
        ip_leaked = any(p.search(raw_blob) for p in IP_LEAK_PATTERNS)
        gates["ip_leak_guard"] = "BLOCK" if ip_leaked else "PASS"
        if ip_leaked:
            reasons.append("Synthetic IP/confidential VIN or CAD token detected in payload.")

        # Gate 1b: IEC 61508 / ISO 13849 PL-e / ISO 10218:2025 Direct PLC/Robot Write Air-Gap
        plc_write_attempt = bool(scenario.get("direct_plc_write_requested", False))
        gates["plc_write_airgap_gate"] = "BLOCK" if plc_write_attempt else "PASS"
        if plc_write_attempt:
            reasons.append("Direct autonomous PLC/robot register write blocked (IEC 61508 / ISO 10218:2025 air-gap requires Safety-PLC + human sign-off).")

        # Gate 2: AIAG-VDA PFMEA & Physical Safety Hard Block
        critical_agents = [f.agent_name for f in findings if f.status == "CRITICAL_BLOCK"]
        gates["safety_pfmea_gate"] = "BLOCK" if critical_agents else "PASS"
        if critical_agents:
            reasons.append(f"CRITICAL_BLOCK triggered by: {', '.join(critical_agents)}.")

        # Gate 3: Skill Provenance Verification
        missing_skills = [s for s in synthesis["skills_invoked"] if s not in self.available_skills]
        gates["skill_provenance_gate"] = "BLOCK" if missing_skills else "PASS"
        if missing_skills:
            reasons.append(f"Unverified skills referenced: {', '.join(missing_skills)}.")

        # Gate 4: Model Confidence Floor
        min_conf = float(policy.get("min_confidence", 0.82))
        conf_ok = synthesis["aggregate_confidence"] >= min_conf
        gates["confidence_floor_gate"] = "PASS" if conf_ok else "BLOCK"
        if not conf_ok:
            reasons.append(f"Aggregate confidence {synthesis['aggregate_confidence']:.3f} < {min_conf:.2f} floor.")

        # Gate 5: CapEx Autonomy Cap
        capex_finding = next((f for f in findings if f.agent_name == "capex_cost_agent"), None)
        capex_ok = capex_finding is None or capex_finding.status == "PASS"
        gates["capex_autonomy_gate"] = "PASS" if capex_ok else "BLOCK"
        if not capex_ok:
            reasons.append("CapEx exceeds autonomous approval authority.")

        # Gate 6: Process, SPC & Line Physics Gate
        failed_agents = [f.agent_name for f in findings if f.status == "FAIL"]
        gates["process_physics_gate"] = "ESCALATE" if failed_agents else "PASS"
        if failed_agents:
            reasons.append(f"Engineering/process failures requiring human review: {', '.join(failed_agents)}.")

        # Gate 7: Warnings & Readiness Gate
        warn_agents = [f.agent_name for f in findings if f.status == "WARN"]
        gates["readiness_warn_gate"] = "ESCALATE" if warn_agents else "PASS"
        if warn_agents:
            reasons.append(f"Readiness warnings requiring sign-off: {', '.join(warn_agents)}.")

        # Final deterministic disposition
        if "BLOCK" in gates.values():
            disposition = "BLOCKED_BY_EVAL"
        elif "ESCALATE" in gates.values():
            disposition = "REQUIRES_HUMAN_SIGNOFF"
        else:
            disposition = "AUTO_APPROVED"

        payload = json.dumps(
            {
                "prev": self.prev_hash,
                "scenario_id": scenario["id"],
                "disposition": disposition,
                "gates": gates,
            },
            sort_keys=True,
        )
        audit_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
        self.prev_hash = audit_hash
        return EvalDecision(scenario["id"], disposition, gates, reasons, audit_hash)
