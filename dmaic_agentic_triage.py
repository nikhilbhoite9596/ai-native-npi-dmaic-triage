#!/usr/bin/env python3
"""
AI-Native Stamping DMAIC & NPI 4-Agent Triage Pipeline
======================================================
A clean, zero-dependency Python 3.10+ reference implementation of:
  1. Synthetic Stamping Press-Line SPC telemetry generation
  2. Parallel 4-Agent DMAIC Triage Orchestration (ThreadPoolExecutor)
  3. Deterministic "Evals-Over-Roadmaps" Governance Gates
  4. SHA-256 Chained Audit Logging for Human-in-the-Loop (HITL) sign-off

All manufacturing data in this script is 100% synthetic and non-proprietary.

Usage:
    python3 dmaic_agentic_triage.py
    python3 dmaic_agentic_triage.py --scenario all
    python3 dmaic_agentic_triage.py --scenario homeline_oee --capex-limit 25000
    python3 dmaic_agentic_triage.py --scenario transfer_split --json --export-audit audit_log.json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import statistics
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional


# ---------------------------------------------------------------------------
# Data Models
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SyntheticScenario:
    key: str
    title: str
    metric_name: str
    unit: str
    usl: float
    lsl: float
    target: float
    lot_labels: List[str]
    measurements: List[float]
    baseline_scrap_pct: float
    observed_scrap_pct: float
    process_signals: Dict[str, Any]
    supplier_signals: Dict[str, Any]
    estimated_cost_usd: float
    model_confidence: float  # 0.0 - 1.0
    is_synthetic: bool = True


@dataclass
class AgentReport:
    agent_name: str
    role: str
    summary: str
    metrics: Dict[str, Any]
    recommendations: List[str] = field(default_factory=list)


@dataclass
class EvalGateResult:
    gate_id: str
    gate_name: str
    status: str  # PASS | HUMAN_REVIEW | BLOCKED
    detail: str


@dataclass
class TriageDecision:
    timestamp_utc: str
    scenario_key: str
    scenario_title: str
    disposition: str  # AUTO_APPROVED | REQUIRES_HUMAN_SIGNOFF | BLOCKED_BY_EVAL
    estimated_cost_usd: float
    model_confidence: float
    agent_reports: List[AgentReport]
    eval_gates: List[EvalGateResult]
    containment_plan: List[str]
    audit_hash: str = ""


# ---------------------------------------------------------------------------
# Synthetic Manufacturing SPC Scenarios (Non-Proprietary Demo Data)
# ---------------------------------------------------------------------------

SCENARIOS: Dict[str, SyntheticScenario] = {
    "transfer_split": SyntheticScenario(
        key="transfer_split",
        title="Transfer Die Line 4 — Split & Thinning Drift (NPI Ramp)",
        metric_name="Max Panel Thinning",
        unit="%",
        usl=22.0,
        lsl=10.0,
        target=16.5,
        lot_labels=[f"L{i}" for i in range(1, 13)],
        measurements=[16.8, 17.2, 17.5, 18.1, 18.9, 19.4, 20.6, 21.8, 22.9, 23.4, 22.6, 23.1],
        baseline_scrap_pct=1.1,
        observed_scrap_pct=4.6,
        process_signals={
            "station": "Station 3 Draw Bead",
            "blank_holder_tonnage_delta_pct": +9.0,
            "lube_viscosity_status": "Grade-B drop (-14% viscosity)",
            "coil_lot_shift_start": "L9",
        },
        supplier_signals={
            "backup_coil_buffer_hours": 48,
            "line_stoppage_avoided_hours": 36,
            "sop_launch_slip_days": 0,
        },
        estimated_cost_usd=12400.0,
        model_confidence=0.91,
    ),
    "homeline_oee": SyntheticScenario(
        key="homeline_oee",
        title="Tandem Press Homeline Commissioning — OEE Bottleneck",
        metric_name="Press Line Throughput",
        unit="SPM",
        usl=18.0,
        lsl=11.0,
        target=16.0,
        lot_labels=[f"S{i}" for i in range(1, 13)],
        measurements=[11.4, 12.0, 12.2, 12.8, 13.1, 12.9, 13.4, 13.2, 13.5, 13.3, 13.6, 13.4],
        baseline_scrap_pct=1.2,
        observed_scrap_pct=1.4,
        process_signals={
            "station": "Press 2-to-3 Crossbar Handoff",
            "part_lift_interference_ms": 240,
            "die_clearance_status": "Within nominal spec",
            "target_spm": 16.0,
        },
        supplier_signals={
            "weekly_ramp_deficit_units": 1850,
            "integrator_window": "Available Tuesday",
            "sop_launch_slip_days": 4,
        },
        estimated_cost_usd=21500.0,
        model_confidence=0.85,
    ),
    "supplier_bom": SyntheticScenario(
        key="supplier_bom",
        title="Tier-1 Progressive Die Vendor Slip — Launch Schedule Risk",
        metric_name="Insert Dimensional Deviation",
        unit="mm",
        usl=0.15,
        lsl=-0.15,
        target=0.00,
        lot_labels=[f"W{i}" for i in range(1, 13)],
        measurements=[0.01, -0.02, 0.02, 0.00, -0.01, 0.03, 0.02, -0.02, 0.01, 0.00, -0.01, 0.02],
        baseline_scrap_pct=0.8,
        observed_scrap_pct=0.9,
        process_signals={
            "station": "Progressive Die Insert #7",
            "root_cause": "Heat-treat distortion requiring secondary wire-EDM rework",
            "final_part_dimensional_risk": "Low (post-EDM CMM verified)",
        },
        supplier_signals={
            "por_slip_days": 11,
            "critical_path_float_days": 5,
            "recovery_days_with_expedite": 8,
            "net_launch_slip_days": 3,
        },
        estimated_cost_usd=14800.0,
        model_confidence=0.93,
    ),
}


# ---------------------------------------------------------------------------
# Statistical Process Control (SPC) Math
# ---------------------------------------------------------------------------

def compute_spc_stats(measurements: List[float], usl: float, lsl: float) -> Dict[str, Any]:
    """Compute sample mean, stdev, Cp, Cpk, and specification breaches."""
    if len(measurements) < 2:
        raise ValueError("At least 2 measurements are required for SPC analysis.")
    mean_val = statistics.mean(measurements)
    stdev_val = statistics.stdev(measurements)
    if stdev_val == 0:
        cp = float("inf")
        cpk = float("inf")
    else:
        cp = (usl - lsl) / (6.0 * stdev_val)
        cpu = (usl - mean_val) / (3.0 * stdev_val)
        cpl = (mean_val - lsl) / (3.0 * stdev_val)
        cpk = min(cpu, cpl)

    breaches = [idx for idx, v in enumerate(measurements) if v > usl or v < lsl]
    return {
        "count": len(measurements),
        "mean": round(mean_val, 3),
        "stdev": round(stdev_val, 3),
        "cp": round(cp, 2),
        "cpk": round(cpk, 2),
        "spec_breach_count": len(breaches),
        "spec_breach_indices": breaches,
    }


# ---------------------------------------------------------------------------
# 4 Specialist Agents (Parallel Shard Architecture)
# ---------------------------------------------------------------------------

def run_spc_telemetry_agent(sc: SyntheticScenario) -> AgentReport:
    """Agent 1: Ingests lot telemetry and computes SPC capability indices."""
    spc = compute_spc_stats(sc.measurements, sc.usl, sc.lsl)
    breached_lots = [sc.lot_labels[i] for i in spc["spec_breach_indices"]]
    summary = (
        f"Analyzed {spc['count']} {sc.metric_name} samples "
        f"(mean={spc['mean']}{sc.unit}, stdev={spc['stdev']}{sc.unit}, Cpk={spc['cpk']}). "
        f"Spec breaches: {spc['spec_breach_count']} ({', '.join(breached_lots) if breached_lots else 'none'})."
    )
    recs = []
    if spc["spec_breach_count"] > 0:
        recs.append(f"Quarantine out-of-spec lots ({', '.join(breached_lots)}) for 100% containment check.")
    else:
        recs.append("Dimensional telemetry within control limits; maintain standard SPC sampling cadence.")
    return AgentReport(
        agent_name="Agent 1 · SPC & Telemetry",
        role="Measure / Data Ingest",
        summary=summary,
        metrics=spc,
        recommendations=recs,
    )


def run_dmaic_formability_agent(sc: SyntheticScenario) -> AgentReport:
    """Agent 2: Correlates process parameters to identify DMAIC root cause."""
    sig = sc.process_signals
    if sc.key == "transfer_split":
        summary = (
            f"Correlated thinning drift at {sig['station']} with "
            f"{sig['blank_holder_tonnage_delta_pct']:+.1f}% blank-holder tonnage variance "
            f"and {sig['lube_viscosity_status']} starting at {sig['coil_lot_shift_start']}."
        )
        recs = [
            "Re-calibrate Station 3 cushion pins and verify draw-bead contact pattern.",
            "Lock lubricant viscosity spec and run 50-piece capability validation (target Cpk >= 1.33).",
        ]
    elif sc.key == "homeline_oee":
        summary = (
            f"Isolated throughput cap at {sig['station']}: {sig['part_lift_interference_ms']}ms "
            f"cam/crossbar interference window; {sig['die_clearance_status']}."
        )
        recs = [
            "Validate 240ms crossbar collision envelope in offline simulation before press entry.",
            "Re-time Press 2 servo-cam profile and execute 4-hour continuous endurance test.",
        ]
    else:
        summary = (
            f"Root cause isolated to {sig['station']}: {sig['root_cause']}. "
            f"Part quality risk: {sig['final_part_dimensional_risk']}."
        )
        recs = [
            "Require daily CMM inspection sign-off on reworked Insert #7 before shipment.",
            "Pre-stage homeline bolster and automation dry-run in parallel prior to die arrival.",
        ]
    return AgentReport(
        agent_name="Agent 2 · DMAIC Formability & Process",
        role="Analyze / Root Cause",
        summary=summary,
        metrics=sig,
        recommendations=recs,
    )


def run_npi_schedule_risk_agent(sc: SyntheticScenario) -> AgentReport:
    """Agent 3: Quantifies NPI launch schedule slip, volume risk, and supplier mitigation."""
    sup = sc.supplier_signals
    if sc.key == "transfer_split":
        summary = (
            f"Containment avoids ~{sup['line_stoppage_avoided_hours']}h line stoppage; "
            f"backup coil supplier holds {sup['backup_coil_buffer_hours']}h buffer stock "
            f"(net SOP slip: {sup['sop_launch_slip_days']} days)."
        )
        recs = ["Reserve 48h backup coil allocation until primary coil lot root cause closes."]
    elif sc.key == "homeline_oee":
        summary = (
            f"Unresolved OEE gap risks {sup['weekly_ramp_deficit_units']} units/week ramp deficit "
            f"and {sup['sop_launch_slip_days']}-day launch slip; integrator {sup['integrator_window']}."
        )
        recs = ["Lock Tuesday integrator window pending CapEx sign-off to protect Q1 ramp volume."]
    else:
        summary = (
            f"Vendor slipped {sup['por_slip_days']} days vs. {sup['critical_path_float_days']}-day float; "
            f"air-freight + dual-shift tryout recovers {sup['recovery_days_with_expedite']} days "
            f"(net slip: {sup['net_launch_slip_days']} days)."
        )
        recs = ["Issue expedite PO tied to daily supplier war-room checkpoint until T2 buy-off."]
    return AgentReport(
        agent_name="Agent 3 · NPI & Supplier Risk",
        role="Improve / Schedule Mitigation",
        summary=summary,
        metrics=sup,
        recommendations=recs,
    )


def run_executive_readout_agent(
    sc: SyntheticScenario,
    upstream_reports: List[AgentReport],
) -> AgentReport:
    """Agent 4: Synthesizes parallel agent outputs into an executive OPM brief."""
    all_actions: List[str] = []
    for rep in upstream_reports:
        all_actions.extend(rep.recommendations)

    summary = (
        f"Synthesized 3 specialist shards for '{sc.title}'. "
        f"Estimated corrective cost: ${sc.estimated_cost_usd:,.0f} | "
        f"Model confidence: {sc.model_confidence:.0%} | "
        f"Scrap delta: {sc.baseline_scrap_pct:.1f}% -> {sc.observed_scrap_pct:.1f}%."
    )
    return AgentReport(
        agent_name="Agent 4 · Executive Readout",
        role="Control / OPM Decision Brief",
        summary=summary,
        metrics={
            "estimated_cost_usd": sc.estimated_cost_usd,
            "model_confidence": sc.model_confidence,
            "action_count": len(all_actions),
        },
        recommendations=all_actions,
    )


# ---------------------------------------------------------------------------
# Deterministic "Evals-Over-Roadmaps" Governance Engine
# ---------------------------------------------------------------------------

RESTRICTED_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),  # SSN pattern
    re.compile(r"\bPROPRIETARY_SECRET\b", re.IGNORECASE),
    re.compile(r"\bCONFIDENTIAL_VIN_[A-Z0-9]+\b", re.IGNORECASE),
]


class GovernanceEngine:
    """Evaluates agent outputs against deterministic quality, spend, and IP guardrails."""

    def __init__(
        self,
        cpk_floor: float = 1.33,
        confidence_gate: float = 0.88,
        capex_limit_usd: float = 15000.0,
    ) -> None:
        self.cpk_floor = cpk_floor
        self.confidence_gate = confidence_gate
        self.capex_limit_usd = capex_limit_usd

    def evaluate(
        self,
        sc: SyntheticScenario,
        spc_metrics: Dict[str, Any],
        containment_plan: List[str],
        serialized_payload: str,
    ) -> List[EvalGateResult]:
        gates: List[EvalGateResult] = []

        # Gate 1: Statistical Capability (Cpk >= 1.33)
        cpk = spc_metrics["cpk"]
        if cpk >= self.cpk_floor:
            gates.append(EvalGateResult("cpk_gate", "Statistical Capability Gate", "PASS", f"Cpk={cpk:.2f} >= {self.cpk_floor:.2f}"))
        else:
            gates.append(EvalGateResult("cpk_gate", "Statistical Capability Gate", "HUMAN_REVIEW", f"Cpk={cpk:.2f} < {self.cpk_floor:.2f}; quality sign-off required"))

        # Gate 2: Confidence Floor
        if sc.model_confidence >= self.confidence_gate:
            gates.append(EvalGateResult("confidence_gate", "Agent Confidence Threshold", "PASS", f"{sc.model_confidence:.0%} >= {self.confidence_gate:.0%}"))
        else:
            gates.append(EvalGateResult("confidence_gate", "Agent Confidence Threshold", "BLOCKED", f"{sc.model_confidence:.0%} < {self.confidence_gate:.0%} floor"))

        # Gate 3: CapEx / Tooling Spend Guardrail
        if sc.estimated_cost_usd <= self.capex_limit_usd:
            gates.append(EvalGateResult("capex_gate", "CapEx Spend Guardrail", "PASS", f"${sc.estimated_cost_usd:,.0f} <= ${self.capex_limit_usd:,.0f} limit"))
        else:
            gates.append(EvalGateResult("capex_gate", "CapEx Spend Guardrail", "HUMAN_REVIEW", f"${sc.estimated_cost_usd:,.0f} exceeds ${self.capex_limit_usd:,.0f} auto-approve limit"))

        # Gate 4: IP & Data Redaction Boundary
        leak_found = any(p.search(serialized_payload) for p in RESTRICTED_PATTERNS)
        if sc.is_synthetic and not leak_found:
            gates.append(EvalGateResult("ip_gate", "IP & Data Boundary Check", "PASS", "Verified synthetic boundary; zero restricted tokens"))
        else:
            gates.append(EvalGateResult("ip_gate", "IP & Data Boundary Check", "BLOCKED", "Restricted/proprietary token or non-synthetic flag detected"))

        # Gate 5: Containment & Rollback Completeness
        if len(containment_plan) >= 2:
            gates.append(EvalGateResult("containment_gate", "Containment & Rollback Plan", "PASS", f"{len(containment_plan)} actionable containment steps verified"))
        else:
            gates.append(EvalGateResult("containment_gate", "Containment & Rollback Plan", "BLOCKED", "Insufficient containment/rollback steps"))

        return gates

    @staticmethod
    def resolve_disposition(gates: List[EvalGateResult]) -> str:
        statuses = {g.status for g in gates}
        if "BLOCKED" in statuses:
            return "BLOCKED_BY_EVAL"
        if "HUMAN_REVIEW" in statuses:
            return "REQUIRES_HUMAN_SIGNOFF"
        return "AUTO_APPROVED"


# ---------------------------------------------------------------------------
# Orchestrator & SHA-256 Audit Chain
# ---------------------------------------------------------------------------

def execute_triage_workflow(
    sc: SyntheticScenario,
    governance: GovernanceEngine,
    previous_hash: str = "GENESIS",
    llm_hook: Optional[Callable[[SyntheticScenario, List[AgentReport]], AgentReport]] = None,
) -> TriageDecision:
    """
    Execute Agents 1-3 in parallel, synthesize with Agent 4, enforce deterministic
    eval gates, and stamp an immutable SHA-256 audit hash.
    """
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_spc = pool.submit(run_spc_telemetry_agent, sc)
        f_dmaic = pool.submit(run_dmaic_formability_agent, sc)
        f_npi = pool.submit(run_npi_schedule_risk_agent, sc)
        upstream = [f_spc.result(), f_dmaic.result(), f_npi.result()]

    exec_report = llm_hook(sc, upstream) if llm_hook else run_executive_readout_agent(sc, upstream)
    all_reports = upstream + [exec_report]
    containment_plan = exec_report.recommendations

    payload_text = json.dumps([asdict(r) for r in all_reports], sort_keys=True)
    eval_results = governance.evaluate(sc, upstream[0].metrics, containment_plan, payload_text)
    disposition = governance.resolve_disposition(eval_results)

    timestamp_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    decision = TriageDecision(
        timestamp_utc=timestamp_utc,
        scenario_key=sc.key,
        scenario_title=sc.title,
        disposition=disposition,
        estimated_cost_usd=sc.estimated_cost_usd,
        model_confidence=sc.model_confidence,
        agent_reports=all_reports,
        eval_gates=eval_results,
        containment_plan=containment_plan,
    )

    hash_input = f"{previous_hash}|{timestamp_utc}|{sc.key}|{disposition}|{payload_text}".encode("utf-8")
    decision.audit_hash = hashlib.sha256(hash_input).hexdigest()[:16]
    return decision


# ---------------------------------------------------------------------------
# CLI Reporting
# ---------------------------------------------------------------------------

def print_decision(dec: TriageDecision) -> None:
    line = "=" * 78
    print(f"\n{line}")
    print(f"SCENARIO   : {dec.scenario_title}")
    print(f"DISPOSITION: {dec.disposition}  |  COST: ${dec.estimated_cost_usd:,.0f}  |  CONF: {dec.model_confidence:.0%}")
    print(f"AUDIT HASH : {dec.audit_hash}  |  UTC: {dec.timestamp_utc}")
    print(line)

    print("\n[PARALLEL 4-AGENT SHARDS]")
    for rep in dec.agent_reports:
        print(f"  - {rep.agent_name} ({rep.role})")
        print(f"    {rep.summary}")

    print("\n[DETERMINISTIC EVAL GATES]")
    for g in dec.eval_gates:
        print(f"  [{g.status:<12}] {g.gate_name:<30} -> {g.detail}")

    print("\n[RECOMMENDED CONTAINMENT & ACTION PLAN]")
    for idx, step in enumerate(dec.containment_plan, start=1):
        print(f"  {idx}. {step}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the 4-Agent Stamping DMAIC Triage & Deterministic Eval Pipeline."
    )
    parser.add_argument(
        "--scenario",
        choices=list(SCENARIOS.keys()) + ["all"],
        default="all",
        help="Synthetic scenario to run (default: all).",
    )
    parser.add_argument(
        "--confidence-gate",
        type=float,
        default=0.88,
        help="Minimum confidence threshold (0.0-1.0) before hard block (default: 0.88).",
    )
    parser.add_argument(
        "--capex-limit",
        type=float,
        default=15000.0,
        help="Auto-approve CapEx ceiling in USD (default: 15000).",
    )
    parser.add_argument(
        "--cpk-floor",
        type=float,
        default=1.33,
        help="Minimum Cpk capability threshold before quality review (default: 1.33).",
    )
    parser.add_argument(
        "--export-audit",
        type=Path,
        default=None,
        help="Optional path to export the chained JSON audit log.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON output instead of human-readable report.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    governance = GovernanceEngine(
        cpk_floor=args.cpk_floor,
        confidence_gate=args.confidence_gate,
        capex_limit_usd=args.capex_limit,
    )

    keys = list(SCENARIOS.keys()) if args.scenario == "all" else [args.scenario]
    decisions: List[TriageDecision] = []
    prev_hash = "GENESIS"

    for key in keys:
        dec = execute_triage_workflow(SCENARIOS[key], governance, previous_hash=prev_hash)
        prev_hash = dec.audit_hash
        decisions.append(dec)

    if args.json:
        print(json.dumps([asdict(d) for d in decisions], indent=2))
    else:
        for dec in decisions:
            print_decision(dec)

    if args.export_audit:
        args.export_audit.write_text(
            json.dumps([asdict(d) for d in decisions], indent=2),
            encoding="utf-8",
        )
        print(f"\nExported chained audit log to: {args.export_audit}")


if __name__ == "__main__":
    main()