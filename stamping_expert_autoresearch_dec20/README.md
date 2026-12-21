# Stamping Expert v5.0: Deterministic Process Physics, Multi-Agent Plant OS & Governance Eval Harness

[![Live Interactive Demo](https://img.shields.io/badge/Live_Demo-GitHub_Pages-0ea5e9?style=for-the-badge)](https://nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage/)
[![Python 3.10+ Stdlib](https://img.shields.io/badge/Python-3.10%2B_Zero_Deps-22c55e?style=for-the-badge)](#quick-start)

An **open-source, AI-native automotive stamping engineering and NPI orchestration platform** built by **Nikhil Bhoite** (Staff Process Engineer, Stamping). Designed around a **process-based deterministic physics core** and an **Evals-Over-Roadmaps** governance architecture, v5.0 unifies **4 authoritative engineering physics engines**, all **5 stamping & post-processing line domains**, all **23 plant engineering/operations roles**, **11 reusable `SKILL.md` domain rulebooks**, **7 deterministic safety/governance gates**, and a **safety-gated continuous learning engine**.

## Engineering Principles & Safety Boundaries
- **Deterministic & Traceable:** Every press tonnage, clearance, eccentricity, crank-angle margin, quench rate, and OEE calculation is deterministic, unit-explicit, and carries structured `CalculationProvenance`.
- **No Fabricated Measurements:** Optional or legacy-omitted measurements remain `None` and are explicitly tracked in `assessment_coverage` (legacy adapters quarantine all synthetic reference-derived metrics and findings).
- **Fail-Safe & Advisory-Only:** Every output carries `advisory_only=True` with a strict PLC write airgap (`plc_write_airgap_gate`). Invalid inputs, weakening policy overrides, or unexpected runtime exceptions fail closed to `CRITICAL_BLOCK` (`confidence=0.0`). This platform provides advisory engineering analysis only and makes no claim of IEC 61508, ISO 13849, or ISO 10218 safety certification.

## Authoritative Process Physics Modules (`engineering/`)
All four process modules are exclusively delegated to by `agents/tool_die_physics_agent.py` with typed dataclass/dict inputs, tightening-only policy overrides, and isolated legacy v4.2 adapters:

| Module | Process Domain | Core Physics & Checks | Tests |
| :--- | :--- | :--- | ---: |
| `engineering/blanking.py` | Blanking Line | Shear force, per-side/diametral die clearance, burr ratio, press utilization, coil-edge damage, strip utilization | 8 unit + 9 integration |
| `engineering/tandem.py` | Tandem Press Line | Multi-station loads, 4-corner eccentricity, hydraulic/nitrogen die cushion balance, inter-press transfer margins, Class-A cosmetics, OEE | 12 unit + 14 integration |
| `engineering/transfer.py` | Transfer & Progressive Line | Multi-station bed loads, X-axis center of pressure & overturning moment, press energy, 3D crank-angle sync window, pitch error, forming/Cpk, OEE | 10 unit + 14 integration |
| `engineering/hot_stamping.py` | Hot Stamping (PHS) & 3D Laser | 22MnB5 austenitizing window, soak/dew point, robotic transfer ceiling (<= 7.0 s), CCT quench rate (>= 27.0 C/s), HRC hardness, 3D laser HAZ & N2 gas, OEE | 9 unit + 9 integration |

Plus **12 automated adversarial & continuous-learning evaluation harness tests** (`tests/test_eval_harness.py`) = **97 total tests** (zero external dependencies).

## All 23 Plant Roles Orchestrated (`roles/registry.py` + `agents/`)
| Specialist Agent | Plant Roles Represented | Core Skill |
| :--- | :--- | :--- |
| `spc_oee_agent.py` | Industrial Engineer, Production Engineer | `spc-nelson-eval` |
| `tool_die_physics_agent.py` | Tool & Die Engineer, Process Engineer, Manufacturing Engineer | Authoritative `engineering/*` + Line-Specific Skills |
| `equipment_controls_scada_agent.py` | Equipment Engineer, Controls Engineer, SCADA Engineer | `scada-controls-equipment` |
| `materials_lab_agent.py` | Materials Engineer, Material Testing Lab Assistant | `machine-shop-cnc-materials` |
| `machine_shop_cnc_agent.py` | Machine Shop Specialist, CNC Programmer | `machine-shop-cnc-materials` |
| `quality_dimensional_vse_agent.py` | Quality Engineer, Dimensional Engineer, Vehicle Systems Engineer (VSE) | `npi-ppap-readiness` |
| `logistics_warehouse_cranes_agent.py` | Warehouse Planner, Layout Optimizer, Inventory Control Specialist, Cranes Operations Specialist, Coil Grabber Specialist | `plant-logistics-cranes-planning` |
| `planning_spares_agent.py` | Production Planner, Spares & Maintenance Planner | `plant-logistics-cranes-planning` |
| `pfmea_safety_agent.py` | AIAG-VDA PFMEA Safety Gate (Severity 9-10 Hard Block) | `pfmea-rpn-gate` |
| `capex_cost_agent.py` + `executive_opm_agent.py` | New Product Launch Executor & Orchestrator (NPI/OPM/EPM) | `npi-ppap-readiness` |

## Quick Start
```bash
# 1. Run all 97 engineering, integration, adversarial & continuous-learning tests
python3 -m unittest discover -s tests -v

# 2. Run all 5 stamping & post-processing line scenarios across all 23 roles
python3 dmaic_agentic_triage.py --scenario all

# 3. Run standalone and end-to-end agent examples for any process
python3 examples/blanking_agent_e2e.py
python3 examples/tandem_agent_e2e.py
python3 examples/transfer_agent_e2e.py
python3 examples/hot_stamping_agent_e2e.py

# 4. List all 23 plant roles and line mappings
python3 dmaic_agentic_triage.py --list-roles

# 5. Run 3 safety-gated continuous learning cycles
python3 dmaic_agentic_triage.py --continuous --cycles 3
```

*All data, telemetry, coil specs, and scenarios in this repository are 100% synthetic and non-proprietary.*
