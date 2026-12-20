# AI-Native Stamping DMAIC & NPI Agentic Triage

A zero-dependency Python 3.10+ reference implementation demonstrating **parallel multi-agent operations triage** paired with **deterministic "Evals-Over-Roadmaps" governance gates** for high-volume hardware New Product Introduction (NPI) and manufacturing process engineering.

Designed as a public, non-proprietary portfolio artifact by **Nikhil Bhoite**, this repository illustrates how Industrial Engineering and Statistical Process Control (`Cp`/`Cpk`, DMAIC) translate directly into verifiable guardrails for AI-assisted program management. All telemetry, press-line measurements, and supplier records are 100% synthetic.

## Why "Evals Over Roadmaps"?

In physical-world hardware launches, unverified AI recommendations cannot go straight to the factory floor. Traditional roadmaps assume linear human workflows; AI-native operations require **parallel specialist execution** bounded by **deterministic pass/fail evaluation gates** and an immutable audit trail before any tooling change, CapEx spend, or line release occurs.

## System Architecture

```mermaid
flowchart TD
    S["Synthetic Stamping SPC Scenario"] --> P["Parallel Orchestrator (ThreadPoolExecutor)"]
    P --> A1["Agent 1: SPC & Telemetry (Measure)"]
    P --> A2["Agent 2: DMAIC Formability & Process (Analyze)"]
    P --> A3["Agent 3: NPI & Supplier Risk (Improve)"]
    A1 --> A4["Agent 4: Executive Readout (Control / Optional LLM Hook)"]
    A2 --> A4
    A3 --> A4
    A4 --> G["GovernanceEngine: 5 Deterministic Eval Gates"]
    G --> H["SHA-256 Chained Audit Log"]
    H --> D1["AUTO_APPROVED"]
    H --> D2["REQUIRES_HUMAN_SIGNOFF"]
    H --> D3["BLOCKED_BY_EVAL"]
```

## Deterministic Eval Gates

Every agentic triage run is evaluated by `GovernanceEngine` against five explicit rules before a final disposition is issued:

| Gate Name | Default Rule | Triggered Status | Operational Purpose |
| :--- | :--- | :--- | :--- |
| Statistical Capability Gate | `Cpk >= 1.33` | `HUMAN_REVIEW` | Blocks automated release when process capability falls below floor |
| Agent Confidence Threshold | `confidence >= 0.88` | `BLOCKED` | Hard-stops low-confidence recommendations from reaching the line |
| CapEx Spend Guardrail | `cost <= $15,000` | `HUMAN_REVIEW` | Routes tooling rework or vendor expedites above ceiling to OPM sign-off |
| IP & Data Boundary Check | Synthetic flag + regex scan | `BLOCKED` | Prevents restricted tokens or proprietary identifiers from leaking |
| Containment & Rollback Plan | `>= 2` concrete steps | `BLOCKED` | Ensures every corrective action includes verifiable containment |

## Quickstart & CLI Usage

No external packages or API keys are required. Clone the repository and run directly with Python 3.10+:

```bash
# Run all three synthetic manufacturing scenarios
python3 dmaic_agentic_triage.py --scenario all

# Run a single scenario with a custom CapEx auto-approve ceiling
python3 dmaic_agentic_triage.py --scenario homeline_oee --capex-limit 25000

# Tighten the confidence floor and export a SHA-256 chained JSON audit log
python3 dmaic_agentic_triage.py --scenario transfer_split --confidence-gate 0.90 --export-audit audit_log.json

# Emit machine-readable JSON for CI/CD or downstream dashboards
python3 dmaic_agentic_triage.py --scenario all --json
```

### CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--scenario` | `all` | Scenario to execute: `transfer_split`, `homeline_oee`, `supplier_bom`, or `all` |
| `--confidence-gate` | `0.88` | Minimum model confidence (`0.0`–`1.0`) required to pass without hard block |
| `--capex-limit` | `15000.0` | Maximum corrective spend in USD eligible for auto-approval |
| `--cpk-floor` | `1.33` | Minimum `Cpk` capability floor before quality sign-off is required |
| `--export-audit` | `None` | File path to write the SHA-256 chained JSON audit log |
| `--json` | `False` | Print structured JSON output to stdout instead of the formatted CLI brief |

## Synthetic Scenarios & Sample Output

Running `python3 dmaic_agentic_triage.py --scenario all` exercises all three governance outcomes out of the box:

| Scenario Key | Physical-World Problem | Real Computed `Cpk` | Cost / Conf | Disposition |
| :--- | :--- | :--- | :--- | :--- |
| `transfer_split` | Transfer Die Line 4 — Split & Thinning Drift | `0.24` (4 UCL breaches) | `$12,400` / `91%` | `REQUIRES_HUMAN_SIGNOFF` |
| `homeline_oee` | Tandem Press Homeline Commissioning — OEE Bottleneck | `0.92` | `$21,500` / `85%` | `BLOCKED_BY_EVAL` |
| `supplier_bom` | Tier-1 Progressive Die Vendor Slip — Launch Risk | `2.90` | `$14,800` / `93%` | `AUTO_APPROVED` |

### Excerpted Terminal Output (`transfer_split`)

```text
==============================================================================
SCENARIO   : Transfer Die Line 4 — Split & Thinning Drift (NPI Ramp)
DISPOSITION: REQUIRES_HUMAN_SIGNOFF  |  COST: $12,400  |  CONF: 91%
AUDIT HASH : 38464e5bb9535d9b  |  UTC: 2026-12-20T02:49:07+00:00
==============================================================================

[PARALLEL 4-AGENT SHARDS]
  - Agent 1 · SPC & Telemetry (Measure / Data Ingest)
    Analyzed 12 Max Panel Thinning samples (mean=20.192%, stdev=2.505%, Cpk=0.24). Spec breaches: 4 (L9, L10, L11, L12).
  - Agent 2 · DMAIC Formability & Process (Analyze / Root Cause)
    Correlated thinning drift at Station 3 Draw Bead with +9.0% blank-holder tonnage variance and Grade-B drop (-14% viscosity) starting at L9.
  - Agent 3 · NPI & Supplier Risk (Improve / Schedule Mitigation)
    Containment avoids ~36h line stoppage; backup coil supplier holds 48h buffer stock (net SOP slip: 0 days).
  - Agent 4 · Executive Readout (Control / OPM Decision Brief)
    Synthesized 3 specialist shards for 'Transfer Die Line 4 — Split & Thinning Drift (NPI Ramp)'. Estimated corrective cost: $12,400 | Model confidence: 91% | Scrap delta: 1.1% -> 4.6%.

[DETERMINISTIC EVAL GATES]
  [HUMAN_REVIEW] Statistical Capability Gate    -> Cpk=0.24 < 1.33; quality sign-off required
  [PASS        ] Agent Confidence Threshold     -> 91% >= 88%
  [PASS        ] CapEx Spend Guardrail          -> $12,400 <= $15,000 limit
  [PASS        ] IP & Data Boundary Check       -> Verified synthetic boundary; zero restricted tokens
  [PASS        ] Containment & Rollback Plan    -> 4 actionable containment steps verified
```

## Extending with a Live LLM Provider

The orchestrator (`execute_triage_workflow`) accepts an optional `llm_hook(scenario, upstream_reports) -> AgentReport` callable. You can wire Agent 4 to Gemini, Claude, or OpenAI for live executive synthesis while keeping Agents 1–3, `compute_spc_stats`, `GovernanceEngine`, and the SHA-256 audit chain strictly deterministic.

## Interactive Browser Companion

Pair this script with `ai_npi_agentic_command_center.html` (hostable directly on GitHub Pages) for a live interactive demo featuring SPC control charts, toggleable eval gates, and an immutable browser audit log.

## Data & IP Notice

All datasets, lot numbers, tooling names, and financial figures in this repository are synthetically generated for architectural demonstration and contain zero proprietary or employer-confidential information.
