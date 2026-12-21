# Stamping Expert: Governed AI-Native Industrial Commissioning & Process Physics Platform

[![Live Interactive Demo](https://img.shields.io/badge/Live_Demo-GitHub_Pages-0ea5e9?style=for-the-badge)](https://nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage/)
[![Python 3.10+ Stdlib](https://img.shields.io/badge/Python-3.10%2B_Zero_Deps-22c55e?style=for-the-badge)](#quick-start)

An **open-source, AI-native industrial engineering and NPI commissioning platform** built by **Nikhil Bhoite** (Staff Process Engineer, Stamping). Architected as a **3-layer governed platform** (Deterministic Physics & Batch Evidence Core -> Multi-Provider AI Orchestration & Adversarial Critic -> Domain-Agnostic Portability Core), the repository runs on **Python 3 standard library only** (zero external runtime dependencies) and passes **143 automated unit, integration, and adversarial tests**.

## Architecture Overview (3-Layer Governed Stack)

1. **Layer 1 — Deterministic Engineering & Batch Evidence Core (`engineering/`):**
   - **4 Authoritative Stamping & Laser Physics Engines:** `blanking.py`, `tandem.py`, `transfer.py`, and `hot_stamping.py` (delegated exclusively by `agents/tool_die_physics_agent.py` with tightening-only policy overrides and `CalculationProvenance`).
   - **Phase A — Batch SPC & Commissioning Review Engine (`engineering/spc.py`, `engineering/commissioning.py`):**
     - Strict fail-closed CSV parser (rejects duplicate headers, ambiguous columns, unit mismatches, non-monotonic timestamps, booleans, non-finite values, and `<2` rows).
     - I-MR control chart math ($\hat{\sigma}_{\text{within}} = \overline{MR}/1.128$, overall $s$ for $P_p/P_{pk}$), stability-first capability classification (`validated_capability` vs. `descriptive_only_unstable` vs. `underpowered_sample` vs. `indeterminate_zero_variance`), and policy-versioned Nelson Rules 1–8 with reproducible row/window/threshold provenance.
     - 3-state commissioning gate (`PASS`, `REVIEW_REQUIRED`, `CRITICAL_BLOCK`), frozen `action_register.v1` contract with SHA-256 audit digests, and explicit authorized human sign-off (`record_human_signoff`) that blocks `APPROVED` on `CRITICAL_BLOCK`.

2. **Layer 2 — Provider-Agnostic Multi-Agent Orchestration & Adversarial Governance (`orchestration/`, `governance/adversarial_eval.py`):**
   - **Provider-Agnostic LLM Adapters (`orchestration/llm_adapter.py`):** Zero-dependency REST adapters for **Gemini**, **OpenAI**, and **Anthropic** (via `urllib.request`, API keys read from env vars), plus `DeterministicGroundedMockProvider` and `AdversarialFaultInjectionProvider` for offline CI and red-team benchmarking.
   - **Multi-Agent Pipeline & Independent Deterministic Critic (`orchestration/multi_agent.py`):** Consumes frozen `action_register.v1` payloads across Specialist Agents, Orchestrator synthesis, and an independent `DeterministicGovernanceCritic` emitting `orchestrated_review.v1`.
   - **Adversarial Zero-Hallucination Benchmark (`governance/adversarial_eval.py`):** 10-scenario suite verifying **0 unsupported numerical claims escaped**, **0 `CRITICAL_BLOCK` downgrades escaped**, **0 PLC airgap breaches escaped**, and fail-closed `confidence=0.0` on malformed JSON or provider timeouts.

3. **Layer 3 — Domain-Agnostic Core & Cross-Industry Portability (`core/domain_portability.py`, `domains/`):**
   - **`IndustrialDomainAdapter` + `DomainRegistry`:** Single governed pipeline (`run_governed_commissioning`) shared across distinct physical-world verticals without duplicating SPC, commissioning, or governance code.
   - **Verified Verticals:** `stamping_press_npi` (`domains/stamping_adapter.py`) and `datacenter_cdu_commissioning` (`domains/datacenter_cooling_adapter.py`, AI Data Center Liquid-Cooling CDU thermal commissioning) producing identical `action_register.v1` + `orchestrated_review.v1` contracts and identical adversarial protection.

## Engineering Principles & Safety Boundaries
- **Deterministic Authority:** LLMs never calculate or invent physical or statistical values; every number in agent output is audited against `action_register.v1`.
- **Fail-Closed & Advisory-Only:** Every output enforces `advisory_only=True` with a strict PLC/BMS write airgap. Invalid inputs, weakening policy overrides, Critic rejections, or provider failures fail closed to `CRITICAL_BLOCK` (`confidence=0.0`).
- **No Unfounded Safety Claims:** This platform provides advisory engineering analysis only and makes no claim of IEC 61508, ISO 13849, or ISO 10218 safety certification.

## Test Coverage Summary (143 Automated Tests, Zero External Dependencies)

| Suite | Module(s) Covered | Tests |
| :--- | :--- | ---: |
| `test_blanking*.py` | Blanking shear/clearance/burr physics + agent integration | 17 |
| `test_tandem*.py` | Tandem press eccentricity, cushion balance, transfer, OEE | 26 |
| `test_transfer*.py` | Transfer bed loads, overturning moment, 3D crank sync, OEE | 24 |
| `test_hot_stamping*.py` | 22MnB5 austenitizing, quench rate, HRC, 3D laser HAZ | 18 |
| `test_eval_harness.py` | 7 safety/governance gates + continuous learning engine | 12 |
| `test_spc_commissioning.py` | Phase A I-MR SPC, Nelson Rules 1–8, `action_register.v1`, human sign-off | 14 |
| `test_spc_statistical_hardening.py` | MR UCL excursions, `ppk_pass_min`, Jarque-Bera normality, lag-1 autocorrelation, gauge resolution, future calibration | 10 |
| `test_phase_b_orchestration.py` | Phase B multi-provider adapters, Deterministic Critic, 10-scenario adversarial benchmark | 15 |
| `test_phase_c_domain_portability.py` | Phase C `DomainRegistry`, Stamping + Data Center CDU parity & adversarial defense | 7 |

## Quick Start
```bash
# 1. Run all 143 unit, integration, adversarial, and portability tests
python3 -m unittest discover -s tests -v

# 2. Run Phase A (Batch SPC & Commissioning), Phase B (Multi-Agent & Adversarial), and Phase C (Domain Portability)
python3 examples/commissioning_batch_e2e.py
python3 examples/phase_b_orchestration_e2e.py
python3 examples/phase_c_domain_portability_e2e.py

# 3. Run all 5 stamping & post-processing line scenarios across all 23 plant roles
python3 dmaic_agentic_triage.py --scenario all

# 4. Run individual physics + agent end-to-end examples
python3 examples/blanking_agent_e2e.py
python3 examples/tandem_agent_e2e.py
python3 examples/transfer_agent_e2e.py
python3 examples/hot_stamping_agent_e2e.py
```

*All data, telemetry, coil specs, thermal profiles, and scenarios in this repository are 100% synthetic and non-proprietary.*
