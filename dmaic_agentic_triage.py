#!/usr/bin/env python3
"""
AI-Native Stamping DMAIC & NPI 4-Agent Triage Pipeline
======================================================
A zero-dependency Python 3.10+ reference implementation of:
  1. Metric-aware SPC & OEE analytics (one-sided Ppu + Nelson trend rules,
     two-sided Cp/Cpk, and Takt/OEE throughput analysis)
  2. Parallel 4-Agent DMAIC Triage Orchestration (ThreadPoolExecutor)
  3. Stamping Tool & Die domain heuristics (coil certs, FLD margin,
     crank-angle interlock windows, EDM recast-layer & blueing checks)
  4. Deterministic "Evals-Over-Roadmaps" Governance Gates with dynamically
     computed evidence confidence and SHA-256 chained audit logging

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
    spec_type: str  # "one_sided_upper" | "two_sided" | "throughput_oee"
    unit: str
    usl: Optional[float]
    lsl: Optional[float]
    target: float
    lot_labels: List[str]
    measurements: List[float]
    baseline_scrap_pct: float
    observed_scrap_pct: float
    process_signals: Dict[str, Any]
    supplier_signals: Dict[str, Any]
    estimated_cost_usd: float
    availability_pct: Optional[float] = None  # Used for throughput_oee scenarios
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
    computed_confidence: float
    confidence_breakdown: Dict[str, float]
    agent_reports: List[AgentReport]
    eval_gates: List[EvalGateResult]
    containment_plan: List[str]
    audit_hash: str = ""


# ---------------------------------------------------------------------------
# Synthetic Manufacturing SPC & Commissioning Scenarios (Non-Proprietary)
# ---------------------------------------------------------------------------

SCENARIOS: Dict[str, SyntheticScenario] = {
    "transfer_split": SyntheticScenario(
        key="transfer_split",
        title="Transfer Die Line 4 — Split & Thinning Drift (NPI Ramp)",
        metric_name="Max Panel Thinning",
        spec_type="one_sided_upper",
        unit="%",
        usl=22.0,
        lsl=None,  # Thinning is a one-sided upper formability limit (necking/split)
        target=16.5,
        lot_labels=[f"L{i}" for i in range(1, 13)],
        measurements=[16.8, 17.2, 17.5, 18.1, 18.9, 19.4, 20.6, 21.8, 22.9, 23.4, 22.6, 23.1],
        baseline_scrap_pct=1.1,
        observed_scrap_pct=4.6,
        process_signals={
            "station": "Station 3 Draw Bead",
            "coil_lot_shift_start": "L9",
            "coil_cert_delta": "YS +28 MPa, n-value 0.21 -> 0.18, r-bar -0.14",
            "fld_safety_margin_pct": 2.1,  # Target >= 10% below Forming Limit Curve
            "cushion_pressure_delta_pct": +9.0,
            "lube_and_die_surface": "Grade-B viscosity drop (-14%); early draw-bead galling/pickup",
        },
        supplier_signals={
            "backup_coil_buffer_hours": 48,
            "line_stoppage_avoided_hours": 36,
            "sop_launch_slip_days": 0,
        },
        estimated_cost_usd=12400.0,
    ),
    "homeline_oee": SyntheticScenario(
        key="homeline_oee",
        title="Tandem Press Homeline Commissioning — OEE Bottleneck",
        metric_name="Press Line Throughput",
        spec_type="throughput_oee",
        unit="SPM",
        usl=None,
        lsl=None,
        target=16.0,
        lot_labels=[f"S{i}" for i in range(1, 13)],
        measurements=[11.4, 12.0, 12.2, 12.8, 13.1, 12.9, 13.4, 13.2, 13.5, 13.3, 13.6, 13.4],
        baseline_scrap_pct=1.2,
        observed_scrap_pct=1.4,
        availability_pct=91.0,
        process_signals={
            "station": "Press 2-to-3 Inter-Press Crossbar Handoff",
            "crank_angle_interlock_deg": "195-270 deg (constrained by 240ms lift interference)",
            "eoat_vacuum_settle_ms": 115,
            "offline_collision_sim_signed": None,  # Missing offline 3D sim sign-off penalizes confidence
            "die_clearance_status": "Within nominal spec",
        },
        supplier_signals={
            "weekly_ramp_deficit_units": 1850,
            "integrator_window": "Available Tuesday",
            "sop_launch_slip_days": 4,
        },
        estimated_cost_usd=21500.0,
    ),
    "supplier_bom": SyntheticScenario(
        key="supplier_bom",
        title="Tier-1 Progressive Die Vendor Slip — Launch Schedule Risk",
        metric_name="Insert #7 CMM Dimensional Deviation",
        spec_type="two_sided",
        unit="mm",
        usl=0.15,
        lsl=-0.15,
        target=0.00,
        lot_labels=[f"P{i}" for i in range(1, 31)],
        # 30-piece stable post-EDM CMM validation run (proper SPC sample size)
        measurements=[
            0.01, -0.02, 0.02, 0.00, -0.01, 0.03, 0.02, -0.02, 0.01, 0.00,
            -0.01, 0.02, 0.01, -0.01, 0.00, 0.02, -0.02, 0.01, 0.00, -0.01,
            0.02, 0.01, -0.01, 0.00, 0.01, -0.02, 0.01, 0.00, -0.01, 0.01,
        ],
        baseline_scrap_pct=0.8,
        observed_scrap_pct=0.9,
        process_signals={
            "station": "Progressive Die Insert #7",
            "root_cause": "Heat-treat distortion corrected via secondary wire-EDM",
            "edm_recast_layer_check": "Stoned & polished; zero micro-cracks",
            "surface_hardness_hrc": "59 HRC (spec 58-60 HRC)",
            "die_spotting_blueing_pct": 88.0,  # >= 85% bearing contact required
        },
        supplier_signals={
            "por_slip_days": 11,
            "critical_path_float_days": 5,
            "recovery_days_with_expedite": 8,
            "net_launch_slip_days": 3,
        },
        estimated_cost_usd=14800.0,
    ),
}


# ---------------------------------------------------------------------------
# Metric-Aware SPC, Nelson Trend Rules & OEE Math
# ---------------------------------------------------------------------------

def detect_nelson_rule_3(values: List[float], run_length: int = 6) -> bool:
    """Nelson Rule 3: 6+ consecutive points strictly increasing or strictly decreasing."""
    if len(values) < run_length:
        return False
    inc_run = 1
    dec_run = 1
    for prev, curr in zip(values, values[1:]):
        if curr > prev:
            inc_run += 1
            dec_run = 1
        elif curr < prev:
            dec_run += 1
            inc_run = 1
        else:
            inc_run = 1
            dec_run = 1
        if inc_run >= run_length or dec_run >= run_length:
            return True
    return False


def analyze_telemetry(sc: SyntheticScenario) -> Dict[str, Any]:
    """Compute metric-appropriate capability (Ppu/Cpk) or OEE/Takt telemetry."""
    if len(sc.measurements) < 2:
        raise ValueError("At least 2 measurements are required for telemetry analysis.")

    mean_val = statistics.mean(sc.measurements)
    stdev_val = statistics.stdev(sc.measurements)
    nelson_trend = detect_nelson_rule_3(sc.measurements, run_length=6)

    if sc.spec_type == "throughput_oee":
        availability = (sc.availability_pct or 90.0) / 100.0
        performance = mean_val / sc.target
        quality = max(0.0, 1.0 - (sc.observed_scrap_pct / 100.0))
        oee_pct = availability * performance * quality * 100.0
        takt_gap_spm = round(sc.target - mean_val, 2)
        return {
            "spec_type": sc.spec_type,
            "count": len(sc.measurements),
            "mean": round(mean_val, 2),
            "peak": round(max(sc.measurements), 2),
            "stdev": round(stdev_val, 3),
            "target_spm": sc.target,
            "takt_gap_spm": takt_gap_spm,
            "performance_ratio": round(performance, 3),
            "oee_pct": round(oee_pct, 1),
            "nelson_rule_3_trend": nelson_trend,
            "is_statistically_stable": True,  # Ramp curves are expected to trend upward
            "spec_breach_count": 0,
            "spec_breach_indices": [],
        }

    # Dimensional / Formability CTQ
    breaches: List[int] = []
    for idx, v in enumerate(sc.measurements):
        if (sc.usl is not None and v > sc.usl) or (sc.lsl is not None and v < sc.lsl):
            breaches.append(idx)

    is_stable = (not nelson_trend) and (len(breaches) == 0)

    if sc.spec_type == "one_sided_upper":
        assert sc.usl is not None
        ppu = float("inf") if stdev_val == 0 else (sc.usl - mean_val) / (3.0 * stdev_val)
        return {
            "spec_type": sc.spec_type,
            "count": len(sc.measurements),
            "mean": round(mean_val, 3),
            "stdev": round(stdev_val, 3),
            "capability_index_name": "Ppu" if not is_stable else "Cpu",
            "capability_index": round(ppu, 2),
            "cp": None,
            "nelson_rule_3_trend": nelson_trend,
            "is_statistically_stable": is_stable,
            "spec_breach_count": len(breaches),
            "spec_breach_indices": breaches,
        }

    # Two-sided tolerance
    assert sc.usl is not None and sc.lsl is not None
    if stdev_val == 0:
        cp = float("inf")
        cpk = float("inf")
    else:
        cp = (sc.usl - sc.lsl) / (6.0 * stdev_val)
        cpk = min((sc.usl - mean_val) / (3.0 * stdev_val), (mean_val - sc.lsl) / (3.0 * stdev_val))

    return {
        "spec_type": sc.spec_type,
        "count": len(sc.measurements),
        "mean": round(mean_val, 3),
        "stdev": round(stdev_val, 3),
        "capability_index_name": "Ppk" if not is_stable else "Cpk",
        "capability_index": round(cpk, 2),
        "cp": round(cp, 2),
        "nelson_rule_3_trend": nelson_trend,
        "is_statistically_stable": is_stable,
        "spec_breach_count": len(breaches),
        "spec_breach_indices": breaches,
    }


def compute_evidence_confidence(
    sc: SyntheticScenario,
    telemetry: Dict[str, Any],
) -> tuple[float, Dict[str, float]]:
    """
    Deterministically compute agent confidence (0.0 - 1.0) from:
      - Sample-size adequacy (n >= 30 full score; finite-sample penalty below 30)
      - Signal completeness (fraction of process + supplier telemetry keys populated)
      - Process/evidence certainty (stability & spec/OEE alignment)
    """
    # 1. Sample size adequacy (weight 0.20)
    sample_factor = min(1.0, telemetry["count"] / 30.0)

    # 2. Telemetry signal completeness (weight 0.50)
    all_signals = list(sc.process_signals.values()) + list(sc.supplier_signals.values())
    populated = sum(1 for v in all_signals if v is not None and v != "")
    completeness_factor = populated / len(all_signals) if all_signals else 0.0

    # 3. Evidence stability / diagnostic clarity (weight 0.30)
    if sc.spec_type == "throughput_oee":
        # Commissioning with missing offline simulation or large takt deficit lowers certainty
        stability_factor = 0.85 if sc.process_signals.get("offline_collision_sim_signed") else 0.72
    else:
        stability_factor = 1.0 if telemetry["is_statistically_stable"] else 0.88

    score = round(0.20 * sample_factor + 0.50 * completeness_factor + 0.30 * stability_factor, 3)
    breakdown = {
        "sample_adequacy": round(sample_factor, 2),
        "signal_completeness": round(completeness_factor, 2),
        "diagnostic_stability": round(stability_factor, 2),
    }
    return score, breakdown


# ---------------------------------------------------------------------------
# 4 Specialist Agents (Parallel Shard Architecture)
# ---------------------------------------------------------------------------

def run_spc_telemetry_agent(sc: SyntheticScenario) -> AgentReport:
    """Agent 1: Runs metric-aware SPC (Ppu/Cpk + Nelson rules) or OEE/Takt analysis."""
    tel = analyze_telemetry(sc)
    recs: List[str] = []

    if sc.spec_type == "throughput_oee":
        summary = (
            f"Analyzed {tel['count']} commissioning shifts: mean={tel['mean']} SPM "
            f"(target={tel['target_spm']} SPM, gap={tel['takt_gap_spm']} SPM), "
            f"performance={tel['performance_ratio']:.1%}, est. OEE={tel['oee_pct']:.1f}%."
        )
        recs.append("Track press-to-crossbar cycle-time Pareto per shift; do not apply dimensional Cpk to SPM.")
    else:
        breached_lots = [sc.lot_labels[i] for i in tel["spec_breach_indices"]]
        idx_name = tel["capability_index_name"]
        idx_val = tel["capability_index"]
        stability_note = "UNSTABLE (Nelson Rule 3 trend detected; Cpk invalid)" if tel["nelson_rule_3_trend"] else "statistically stable"
        summary = (
            f"Analyzed {tel['count']} {sc.metric_name} samples "
            f"(mean={tel['mean']}{sc.unit}, stdev={tel['stdev']}{sc.unit}, {idx_name}={idx_val}; {stability_note}). "
            f"Spec breaches: {tel['spec_breach_count']} ({', '.join(breached_lots) if breached_lots else 'none'})."
        )
        if tel["spec_breach_count"] > 0:
            recs.append(f"Quarantine out-of-spec lots ({', '.join(breached_lots)}) for 100% ultrasonic/visual containment.")
        else:
            recs.append(f"30-piece CMM run verified in statistical control ({idx_name}={idx_val}); ready for T2 buy-off.")

    return AgentReport(
        agent_name="Agent 1 · SPC & OEE Telemetry",
        role="Measure / Data Ingest",
        summary=summary,
        metrics=tel,
        recommendations=recs,
    )


def run_dmaic_formability_agent(sc: SyntheticScenario) -> AgentReport:
    """Agent 2: Correlates Stamping Tool & Die physics to isolate root cause."""
    sig = sc.process_signals
    if sc.key == "transfer_split":
        summary = (
            f"Correlated {sig['station']} thinning drift from {sig['coil_lot_shift_start']} with "
            f"incoming coil cert shift ({sig['coil_cert_delta']}), FLD margin down to {sig['fld_safety_margin_pct']}%, "
            f"cushion pressure {sig['cushion_pressure_delta_pct']:+.1f}%, and {sig['lube_and_die_surface']}."
        )
        recs = [
            "Audit Coil Lot L9+ mill certs (YS/UTS/n-value/r-bar/gauge) and verify FLD safety margin >= 10%.",
            "Stone out draw-bead galling/pickup, restore lube viscosity spec, and verify cushion pressure uniformity before shimming.",
            "Run 30-piece capability validation post-fix; release line only after process is stable with Cpu >= 1.33.",
        ]
    elif sc.key == "homeline_oee":
        summary = (
            f"Isolated bottleneck at {sig['station']}: crank-angle interlock {sig['crank_angle_interlock_deg']} "
            f"plus {sig['eoat_vacuum_settle_ms']}ms EOAT vacuum settle; offline 3D collision sim sign-off is missing."
        )
        recs = [
            "Complete offline 3D collision & reach validation (Robcad/Process Simulate) for the 195-270 deg interlock window.",
            "Optimize Press 2 servo-cam timing + EOAT vacuum settle and run a 4-hour sustained OEE endurance test (>= 15.5 SPM).",
        ]
    else:
        summary = (
            f"Verified {sig['station']} post-EDM rework: {sig['edm_recast_layer_check']}, "
            f"hardness {sig['surface_hardness_hrc']}, and {sig['die_spotting_blueing_pct']:.0f}% die-spotting blueing contact."
        )
        recs = [
            "Archive wire-EDM recast-layer polish, 59 HRC cert, and 88% blueing contact sheet in the T2/PPAP buy-off packet.",
            "Pre-stage homeline bolster and automation dry-run in parallel prior to die arrival.",
        ]
    return AgentReport(
        agent_name="Agent 2 · Tool & Die Formability",
        role="Analyze / Stamping Physics",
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
        recs = ["Switch to verified backup coil allocation (48h buffer) while mill cert discrepancy closes."]
    elif sc.key == "homeline_oee":
        summary = (
            f"Unresolved OEE gap risks {sup['weekly_ramp_deficit_units']} units/week ramp deficit "
            f"and {sup['sop_launch_slip_days']}-day launch slip; integrator {sup['integrator_window']}."
        )
        recs = ["Hold Tuesday integrator slot pending offline collision sign-off and OPM CapEx approval."]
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
    computed_confidence: float,
) -> AgentReport:
    """Agent 4: Synthesizes parallel agent outputs into an executive OPM brief."""
    all_actions: List[str] = []
    for rep in upstream_reports:
        all_actions.extend(rep.recommendations)

    summary = (
        f"Synthesized 3 specialist shards for '{sc.title}'. "
        f"Estimated corrective cost: ${sc.estimated_cost_usd:,.0f} | "
        f"Computed confidence: {computed_confidence:.1%} | "
        f"Scrap delta: {sc.baseline_scrap_pct:.1f}% -> {sc.observed_scrap_pct:.1f}%."
    )
    return AgentReport(
        agent_name="Agent 4 · Executive Readout",
        role="Control / OPM Decision Brief",
        summary=summary,
        metrics={
            "estimated_cost_usd": sc.estimated_cost_usd,
            "computed_confidence": computed_confidence,
            "action_count": len(all_actions),
        },
        recommendations=all_actions,
    )


# ---------------------------------------------------------------------------
# Deterministic "Evals-Over-Roadmaps" Governance Engine
# ---------------------------------------------------------------------------

RESTRICTED_PATTERNS = [
    re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
    re.compile(r"\bPROPRIETARY_SECRET\b", re.IGNORECASE),
    re.compile(r"\bCONFIDENTIAL_VIN_[A-Z0-9]+\b", re.IGNORECASE),
]


class GovernanceEngine:
    """Evaluates agent outputs against metric-aware deterministic quality, OEE, spend, and IP guardrails."""

    def __init__(
        self,
        capability_floor: float = 1.33,
        takt_ratio_floor: float = 0.95,
        oee_floor_pct: float = 85.0,
        confidence_gate: float = 0.82,
        capex_limit_usd: float = 15000.0,
    ) -> None:
        self.capability_floor = capability_floor
        self.takt_ratio_floor = takt_ratio_floor
        self.oee_floor_pct = oee_floor_pct
        self.confidence_gate = confidence_gate
        self.capex_limit_usd = capex_limit_usd

    def evaluate(
        self,
        sc: SyntheticScenario,
        telemetry: Dict[str, Any],
        computed_confidence: float,
        containment_plan: List[str],
        serialized_payload: str,
    ) -> List[EvalGateResult]:
        gates: List[EvalGateResult] = []

        # Gate 1: Metric-Aware Process / Takt Gate
        if sc.spec_type == "throughput_oee":
            perf = telemetry["performance_ratio"]
            oee = telemetry["oee_pct"]
            if perf >= self.takt_ratio_floor and oee >= self.oee_floor_pct:
                gates.append(EvalGateResult("takt_oee_gate", "Takt & OEE Readiness Gate", "PASS", f"Takt={perf:.1%} >= {self.takt_ratio_floor:.0%}, OEE={oee:.1f}% >= {self.oee_floor_pct:.0f}%"))
            else:
                gates.append(EvalGateResult("takt_oee_gate", "Takt & OEE Readiness Gate", "HUMAN_REVIEW", f"Takt={perf:.1%} (< {self.takt_ratio_floor:.0%}) / OEE={oee:.1f}% (< {self.oee_floor_pct:.0f}%); commissioning lead review required"))
        else:
            idx_name = telemetry["capability_index_name"]
            idx_val = telemetry["capability_index"]
            stable = telemetry["is_statistically_stable"]
            if stable and idx_val >= self.capability_floor:
                gates.append(EvalGateResult("spc_gate", "SPC Capability & Stability Gate", "PASS", f"Stable; {idx_name}={idx_val:.2f} >= {self.capability_floor:.2f}"))
            elif not stable:
                gates.append(EvalGateResult("spc_gate", "SPC Capability & Stability Gate", "HUMAN_REVIEW", f"Unstable (Nelson trend / breaches); {idx_name}={idx_val:.2f} < {self.capability_floor:.2f}; quality sign-off required"))
            else:
                gates.append(EvalGateResult("spc_gate", "SPC Capability & Stability Gate", "HUMAN_REVIEW", f"{idx_name}={idx_val:.2f} < {self.capability_floor:.2f}; quality sign-off required"))

        # Gate 2: Dynamically Computed Evidence Confidence Floor
        if computed_confidence >= self.confidence_gate:
            gates.append(EvalGateResult("confidence_gate", "Computed Confidence Threshold", "PASS", f"{computed_confidence:.1%} >= {self.confidence_gate:.0%}"))
        else:
            gates.append(EvalGateResult("confidence_gate", "Computed Confidence Threshold", "BLOCKED", f"{computed_confidence:.1%} < {self.confidence_gate:.0%} floor (incomplete signals or low sample n)"))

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
    llm_hook: Optional[Callable[[SyntheticScenario, List[AgentReport], float], AgentReport]] = None,
) -> TriageDecision:
    """
    Execute Agents 1-3 in parallel, compute evidence confidence deterministically,
    synthesize with Agent 4, enforce eval gates, and stamp a SHA-256 audit hash.
    """
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_spc = pool.submit(run_spc_telemetry_agent, sc)
        f_dmaic = pool.submit(run_dmaic_formability_agent, sc)
        f_npi = pool.submit(run_npi_schedule_risk_agent, sc)
        upstream = [f_spc.result(), f_dmaic.result(), f_npi.result()]

    telemetry = upstream[0].metrics
    computed_conf, conf_breakdown = compute_evidence_confidence(sc, telemetry)

    exec_report = (
        llm_hook(sc, upstream, computed_conf)
        if llm_hook
        else run_executive_readout_agent(sc, upstream, computed_conf)
    )
    all_reports = upstream + [exec_report]
    containment_plan = exec_report.recommendations

    payload_text = json.dumps([asdict(r) for r in all_reports], sort_keys=True)
    eval_results = governance.evaluate(sc, telemetry, computed_conf, containment_plan, payload_text)
    disposition = governance.resolve_disposition(eval_results)

    timestamp_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    decision = TriageDecision(
        timestamp_utc=timestamp_utc,
        scenario_key=sc.key,
        scenario_title=sc.title,
        disposition=disposition,
        estimated_cost_usd=sc.estimated_cost_usd,
        computed_confidence=computed_conf,
        confidence_breakdown=conf_breakdown,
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
    line = "=" * 80
    cb = dec.confidence_breakdown
    print(f"\n{line}")
    print(f"SCENARIO   : {dec.scenario_title}")
    print(
        f"DISPOSITION: {dec.disposition}  |  COST: ${dec.estimated_cost_usd:,.0f}  |  "
        f"CONF: {dec.computed_confidence:.1%} "
        f"(n={cb['sample_adequacy']:.2f}, sig={cb['signal_completeness']:.2f}, stab={cb['diagnostic_stability']:.2f})"
    )
    print(f"AUDIT HASH : {dec.audit_hash}  |  UTC: {dec.timestamp_utc}")
    print(line)

    print("\n[PARALLEL 4-AGENT SHARDS]")
    for rep in dec.agent_reports:
        print(f"  - {rep.agent_name} ({rep.role})")
        print(f"    {rep.summary}")

    print("\n[DETERMINISTIC EVAL GATES]")
    for g in dec.eval_gates:
        print(f"  [{g.status:<12}] {g.gate_name:<32} -> {g.detail}")

    print("\n[RECOMMENDED CONTAINMENT & ACTION PLAN]")
    for idx, step in enumerate(dec.containment_plan, start=1):
        print(f"  {idx}. {step}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the Staff-Level 4-Agent Stamping DMAIC Triage & Deterministic Eval Pipeline."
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
        default=0.82,
        help="Minimum computed confidence threshold (0.0-1.0) before hard block (default: 0.82).",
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
        help="Minimum Ppu/Cpk capability threshold before quality review (default: 1.33).",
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
        capability_floor=args.cpk_floor,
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