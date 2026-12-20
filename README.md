# AI-Native Stamping DMAIC & NPI Agentic Triage

> **Live Interactive Demo:** [nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage](https://nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage/)

A zero-dependency Python 3.10+ reference implementation and browser Command Center demonstrating **parallel multi-agent operations triage** paired with **deterministic "Evals-Over-Roadmaps" governance gates** for high-volume hardware New Product Introduction (NPI) and stamping process engineering.

Designed as a public, non-proprietary portfolio artifact by **Nikhil Bhoite**, this repository translates Industrial Engineering, Statistical Process Control (one-sided `Ppu`, two-sided `Cp`/`Cpk`, Nelson Rule 3 stability checks), OEE/Takt commissioning analytics, and Stamping Tool & Die physics into verifiable guardrails for AI-assisted program management. All telemetry, press-line measurements, and supplier records are 100% synthetic.

## Why "Evals Over Roadmaps"?

In physical-world hardware launches, unverified AI recommendations cannot go straight to the factory floor. Traditional roadmaps assume linear human workflows; AI-native operations require **parallel specialist execution** bounded by **metric-aware deterministic evaluation gates**, **computed evidence confidence** (no hardcoded scores), and an immutable SHA-256 audit trail before any tooling rework, CapEx spend, or line release occurs.

## System Architecture

```mermaid
flowchart TD
    S["Synthetic Stamping SPC / OEE Scenario"] --> P["Parallel Orchestrator (ThreadPoolExecutor)"]
    P --> A1["Agent 1: SPC & OEE Telemetry"]
    P --> A2["Agent 2: Tool & Die Formability"]
    P --> A3["Agent 3: NPI & Supplier Risk"]
    A1 --> C["Dynamic Evidence Confidence (n, signals, stability)"]
    A1 --> A4["Agent 4: Executive Readout (Optional LLM Hook)"]
    A2 --> A4
    A3 --> A4
    C --> A4
    A4 --> G["GovernanceEngine: 5 Deterministic Eval Gates"]
    G --> H["SHA-256 Chained Audit Log"]
    H --> D1["AUTO_APPROVED"]
    H --> D2["HUMAN_SIGNOFF"]
    H --> D3["BLOCKED_BY_EVAL"]
```

## Metric-Aware Deterministic Eval Gates

Every triage run is evaluated by `GovernanceEngine` against five explicit rules before a final disposition is issued:

| Gate Name | Deterministic Rule | Triggered Status | Engineering Rationale |
| :--- | :--- | :--- | :--- |
| SPC Capability & Stability Gate | Dimensional CTQs: stable (no Nelson Rule 3 trend) and `Ppu`/`Cpk >= 1.33` | `HUMAN_REVIEW` | Prevents invalid `Cpk` claims on drifting processes (e.g., one-sided panel thinning) |
| Takt & OEE Readiness Gate | Throughput CTQs: `Takt >= 95%` and `OEE >= 85%` | `HUMAN_REVIEW` | Evaluates press SPM by OEE/takt loss rather than misapplying dimensional `Cpk` |
| Computed Confidence Threshold | Dynamic score from sample size `n`, signal completeness, and stability `>= 82%` | `BLOCKED` | Hard-stops automated decisions when sample size is small or key sign-offs are missing |
| CapEx Spend Guardrail | Corrective cost `<= $15,000` | `HUMAN_REVIEW` | Routes tooling rework or vendor expedites above ceiling to OPM sign-off |
| IP Boundary & Containment Gates | Synthetic boundary + zero restricted tokens + `>= 2` containment steps | `BLOCKED` | Protects proprietary data and ensures reversible containment before release |

## Quickstart & CLI Usage

Zero external dependencies (Python 3.10+ standard library only). Clone and run immediately:

```bash
# Run all three synthetic stamping & NPI scenarios
python3 dmaic_agentic_triage.py --scenario all

# Run homeline commissioning with a higher CapEx auto-approve limit
python3 dmaic_agentic_triage.py --scenario homeline_oee --capex-limit 25000

# Tighten the computed confidence floor and export a SHA-256 chained audit log
python3 dmaic_agentic_triage.py --scenario transfer_split --confidence-gate 0.85 --export-audit audit_log.json

# Emit machine-readable JSON for CI/CD or downstream dashboards
python3 dmaic_agentic_triage.py --scenario all --json
```

### CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--scenario` | `all` | Scenario to execute: `transfer_split`, `homeline_oee`, `supplier_bom`, or `all` |
| `--confidence-gate` | `0.82` | Minimum computed confidence (`0.0`–`1.0`) required before hard block |
| `--capex-limit` | `15000.0` | Maximum corrective spend in USD eligible for auto-approval |
| `--cpk-floor` | `1.33` | Minimum `Ppu`/`Cpk` capability floor before quality sign-off is required |
| `--export-audit` | `None` | File path to write the SHA-256 chained JSON audit log |
| `--json` | `False` | Print structured JSON output to stdout instead of the formatted CLI brief |

## Synthetic Scenarios & Verified Output

Running `python3 dmaic_agentic_triage.py --scenario all` exercises all three governance dispositions out of the box:

| Scenario Key | Engineering Domain | Primary Metric | Computed Conf | Disposition |
| :--- | :--- | :--- | :--- | :--- |
| `transfer_split` | Transfer Die Line 4 — Thinning/Split Drift | `Ppu = 0.24` (Nelson Rule 3 unstable; 4 UCL breaches) | `84.4%` (`n=12`) | `REQUIRES_HUMAN_SIGNOFF` |
| `homeline_oee` | Tandem Press Commissioning — OEE Bottleneck | `Takt = 80.6%`, `OEE = 72.3%` (missing 3D sim sign-off) | `73.4%` (`n=12`) | `BLOCKED_BY_EVAL` |
| `supplier_bom` | Tier-1 Progressive Die Insert #7 Post-EDM | `Cpk = 3.50` (30-pc CMM, 59 HRC, 88% blueing) | `100.0%` (`n=30`) | `AUTO_APPROVED` |

### Excerpted Terminal Output (`transfer_split`)

```text
================================================================================
SCENARIO   : Transfer Die Line 4 — Split & Thinning Drift (NPI Ramp)
DISPOSITION: REQUIRES_HUMAN_SIGNOFF  |  COST: $12,400  |  CONF: 84.4% (n=0.40, sig=1.00, stab=0.88)
AUDIT HASH : 9f7da4c096daee55  |  UTC: 2026-12-20T04:44:12+00:00
================================================================================

[PARALLEL 4-AGENT SHARDS]
  - Agent 1 · SPC & OEE Telemetry (Measure / Data Ingest)
    Analyzed 12 Max Panel Thinning samples (mean=20.192%, stdev=2.505%, Ppu=0.24; UNSTABLE (Nelson Rule 3 trend detected; Cpk invalid)). Spec breaches: 4 (L9, L10, L11, L12).
  - Agent 2 · Tool & Die Formability (Analyze / Stamping Physics)
    Correlated Station 3 Draw Bead thinning drift from L9 with incoming coil cert shift (YS +28 MPa, n-value 0.21 -> 0.18, r-bar -0.14), FLD margin down to 2.1%, cushion pressure +9.0%, and Grade-B viscosity drop (-14%); early draw-bead galling/pickup.
  - Agent 3 · NPI & Supplier Risk (Improve / Schedule Mitigation)
    Containment avoids ~36h line stoppage; backup coil supplier holds 48h buffer stock (net SOP slip: 0 days).
  - Agent 4 · Executive Readout (Control / OPM Decision Brief)
    Synthesized 3 specialist shards for 'Transfer Die Line 4 — Split & Thinning Drift (NPI Ramp)'. Estimated corrective cost: $12,400 | Computed confidence: 84.4% | Scrap delta: 1.1% -> 4.6%.

[DETERMINISTIC EVAL GATES]
  [HUMAN_REVIEW] SPC Capability & Stability Gate  -> Unstable (Nelson trend / breaches); Ppu=0.24 < 1.33; quality sign-off required
  [PASS        ] Computed Confidence Threshold    -> 84.4% >= 82%
  [PASS        ] CapEx Spend Guardrail            -> $12,400 <= $15,000 limit
  [PASS        ] IP & Data Boundary Check         -> Verified synthetic boundary; zero restricted tokens
  [PASS        ] Containment & Rollback Plan      -> 5 actionable containment steps verified
```

## Repository Structure

- `dmaic_agentic_triage.py` — Zero-dependency Python 3.10+ CLI & parallel 4-agent orchestrator (supports optional `llm_hook` for live Gemini/Claude/OpenAI executive synthesis while keeping deterministic eval gates enforced).
- `index.html` — Single-file interactive browser Command Center served live via GitHub Pages.
- `.github/workflows/ci.yml` — Automated GitHub Actions CI verifying all three scenarios and JSON schema output on every push.
- `LICENSE` — MIT License.

## Data & IP Notice

All datasets, coil lot numbers, tooling names, and financial figures in this repository are synthetically generated for architectural demonstration and contain zero proprietary or employer-confidential information.
