# Stamping Expert v4: All-in-One Plant Multi-Agent OS & Continuous Learning Engine

[![Live Interactive Demo](https://img.shields.io/badge/Live_Demo-GitHub_Pages-0ea5e9?style=for-the-badge)](https://nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage/)
[![Python 3.10+ Stdlib](https://img.shields.io/badge/Python-3.10%2B_Zero_Deps-22c55e?style=for-the-badge)](#quick-start)

An **AI-native, full-plant stamping engineering and NPI orchestration system** built by **Nikhil Bhoite** (Staff Process Engineer, Stamping). Designed around an **Evals-Over-Roadmaps** architecture, it unifies all **5 stamping & post-processing line domains**, all **23 plant engineering/operations roles**, **11 reusable `SKILL.md` domain rulebooks**, **7 deterministic safety/governance gates**, and a **safety-gated infinite-loop continuous learning engine**.

## Full-Plant Line Coverage
- **Blanking Line:** Coil uncoiler tension, 11-roll precision leveler, servo roll feed, shear blade clearance (6-10% gauge), burr height (< 5% gauge), blank camber, and magnetic belt stackers.
- **Tandem Press Line:** Destacker double-blank sensing, multi-zone hydraulic/nitrogen die cushions, crossbar/robotic inter-press automation, and Class-A outer-skin cosmetics (stoning, zebra-board, oil-canning).
- **Transfer & Progressive Line:** Tri-axis servo transfer bars, crank-angle collision interlocks, one-sided `Ppu` thinning + Nelson Rules 2 & 3, and homeline Takt vs. OEE separation.
- **Hot Stamping (PHS) & Post-Processing 3D Laser Lines:** 22MnB5 AlSi austenitizing furnace (900-950 C, dew point -10 to +5 C), robotic transfer (< 7.0 s), water-cooled die quench (> 27 C/s for full martensite > 1,500 MPa / 46-52 HRC), and 5-axis 3D fiber laser trim/pierce (focal offset, kerf, HAZ micro-crack < 50 um).

## All 23 Plant Roles Orchestrated (`roles/registry.py` + `agents/`)
| Specialist Agent | Plant Roles Represented | Core Skill |
| :--- | :--- | :--- |
| `spc_oee_agent.py` | Industrial Engineer, Production Engineer | `spc-nelson-eval` |
| `tool_die_physics_agent.py` | Tool & Die Engineer, Process Engineer, Manufacturing Engineer | Line-Specific (`blanking`, `tandem`, `stamping-formability`, `hot-stamping-laser`) |
| `equipment_controls_scada_agent.py` | Equipment Engineer, Controls Engineer, SCADA Engineer | `scada-controls-equipment` |
| `materials_lab_agent.py` | Materials Engineer, Material Testing Lab Assistant | `machine-shop-cnc-materials` |
| `machine_shop_cnc_agent.py` | Machine Shop Specialist, CNC Programmer | `machine-shop-cnc-materials` |
| `quality_dimensional_vse_agent.py` | Quality Engineer, Dimensional Engineer, Vehicle Systems Engineer (VSE) | `npi-ppap-readiness` |
| `logistics_warehouse_cranes_agent.py` | Warehouse Planner, Layout Optimizer, Inventory Control Specialist, Cranes Operations Specialist, Coil Grabber Specialist | `plant-logistics-cranes-planning` |
| `planning_spares_agent.py` | Production Planner, Spares & Maintenance Planner | `plant-logistics-cranes-planning` |
| `pfmea_safety_agent.py` | AIAG-VDA PFMEA Safety Gate (Severity 9-10 Hard Block) | `pfmea-rpn-gate` |
| `capex_cost_agent.py` + `executive_opm_agent.py` | New Product Launch Executor & Orchestrator (NPI/OPM/EPM) | `npi-ppap-readiness` |

## Continuous Learning & Automated Self-Upgrade Loop (`learning/`)
`learning/continuous_learner.py` runs an infinite-capable closed-loop Kaizen cycle:
1. **Observe & Benchmark:** Evaluates all 5 line scenarios + adversarial red-team stress cases (crane overload, double-blank bypass, martensite loss, synthetic IP leaks).
2. **Shadow Candidate Upgrade:** Proposes threshold/rule refinements in an isolated shadow policy.
3. **Safety-Gated Promotion:** Auto-promotes **only if** safety pass rate = `100%`, IP-leak pass rate = `100%`, and zero benchmark regressions occur; otherwise auto-rolls back and logs to the SHA-256 hash-chained `learning/upgrade_ledger.jsonl`.
4. **Automated 6-Hour Cloud Loop:** `.github/workflows/continuous_learning.yml` runs automatically on a cron schedule via GitHub Actions.

## Quick Start
```bash
# 1. Run the 9-test automated adversarial & continuous-learning eval harness
python3 -m unittest discover -s tests -v

# 2. Run all 5 stamping & post-processing line scenarios across all 23 roles
python3 dmaic_agentic_triage.py --scenario all

# 3. List all 23 plant roles and line mappings
python3 dmaic_agentic_triage.py --list-roles

# 4. Run 3 continuous self-learning & upgrade cycles (or --infinite for 24/7 loop)
python3 dmaic_agentic_triage.py --continuous --cycles 3
```

*All data, telemetry, coil specs, and scenarios in this repository are 100% synthetic and non-proprietary.*
