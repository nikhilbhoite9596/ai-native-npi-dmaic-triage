# Stamping Expert: Governed AI-Native Industrial Commissioning & Process Physics Platform

[![Live Interactive Demo](https://img.shields.io/badge/Live_Demo-GitHub_Pages-0ea5e9?style=for-the-badge)](https://nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage/)
[![Python 3.10+ Stdlib](https://img.shields.io/badge/Python-3.10%2B_Zero_Deps-22c55e?style=for-the-badge)](#quick-start)

An **open-source, AI-native industrial engineering and NPI commissioning platform** built by **Nikhil Bhoite** (Staff Process Engineer, Stamping). Architected as a **3-layer governed platform** (Deterministic Physics, SPC & Evidence Graph Core -> Multi-Provider AI Orchestration, Structured Claim Validator & Adversarial Critic -> Domain-Agnostic Portability Core), the repository runs on **Python 3 standard library only** (zero external runtime dependencies) and passes **159 automated unit, integration, and adversarial tests**.

## Architecture Overview (3-Layer Governed Stack)

1. **Layer 1 — Deterministic Engineering, Batch Evidence & Evidence Graph Core (`engineering/`, `core/evidence_graph.py`):**
   - **4 Authoritative Stamping & Laser Physics Engines:** `blanking.py`, `tandem.py`, `transfer.py`, and `hot_stamping.py` (delegated exclusively by `agents/tool_die_physics_agent.py` with tightening-only policy overrides and `CalculationProvenance`).
   - **Batch SPC & Statistical Hardening (`engineering/spc.py`):**
     - Strict fail-closed CSV parser (rejects duplicate headers, ambiguous columns, unit mismatches, non-monotonic timestamps, booleans, non-finite values, and `<2` rows).
     - I-MR control chart math ($\hat{\sigma}_{\text{within}} = \overline{MR}/1.128$, Moving Range control-limit evaluation $MR_i > UCL_{MR} = 3.267\,\overline{MR}$, overall $s$ for $P_p/P_{pk}$ with `ppk_pass_min` enforcement), stability-first capability classification (`validated_capability` vs. `descriptive_only_unstable` vs. `underpowered_sample` vs. `indeterminate_zero_variance`), policy-versioned Nelson Rules 1–8, and distributional diagnostics (skewness $g_1$, excess kurtosis $g_2$, exact Jarque-Bera $\chi^2_2$ p-value, lag-1 autocorrelation $r_1$, and Wheeler zero-MR gauge resolution check).
   - **Evidence Authenticity, Human Approval Governance & Engineering Evidence Graph (`engineering/commissioning.py`, `core/evidence_graph.py`):**
     - 3-state commissioning gate (`PASS`, `REVIEW_REQUIRED`, `CRITICAL_BLOCK`), frozen `action_register.v1` contract with SHA-256 audit digests, future-dated calibration blocking, SHA-256 CSV integrity binding, equipment/part scope binding, and strict authenticity mode (`require_evidence_authenticity=True`).
     - Explicit authorized human sign-off (`record_human_signoff`) enforcing separation of duties (`requested_by_id != approver_id`), verified packet evidence references, append-only `signoff_history` bound to `register_digest_at_signoff`, `revoke_human_signoff`, and hard block on `APPROVED` over `CRITICAL_BLOCK`.
     - Auditable `EngineeringEvidenceGraph` (`evidence_graph.v1`) linking Part -> Asset -> Evidence Artifacts -> SPC Run -> Violations -> Actions -> Human Sign-off -> AI Review with deterministic `explain_conclusion()`.

2. **Layer 2 — Provider-Agnostic Multi-Agent Orchestration, Structured Claim Validator & Adversarial Governance (`orchestration/`, `governance/adversarial_eval.py`):**
   - **Provider-Agnostic LLM Adapters (`orchestration/llm_adapter.py`):** Zero-dependency REST adapters for **Gemini**, **OpenAI**, and **Anthropic** (via `urllib.request`, API keys read from env vars), plus `DeterministicGroundedMockProvider` and `AdversarialFaultInjectionProvider` for offline CI and red-team benchmarking.
   - **Structured `EngineeringClaim` Validator & Independent Deterministic Critic (`orchestration/claim_validator.py`, `orchestration/multi_agent.py`):** Validates typed `EngineeringClaim` objects with deterministic unit-conversion equivalence (`150 um == 0.15 mm`), scientific-notation spoof detection, prompt-injection detection, and canonical `register.audit_digest_sha256` verification inside `DeterministicGovernanceCritic` (`orchestrated_review.v1`).
   - **Adversarial Zero-Hallucination Benchmark (`governance/adversarial_eval.py`):** 10-scenario Phase B baseline (`run_adversarial_benchmark`) and 16-scenario extended benchmark (`run_extended_adversarial_benchmark`) verifying **0 unsupported numerical claims escaped**, **0 `CRITICAL_BLOCK` downgrades escaped**, **0 PLC airgap breaches escaped**, and fail-closed `confidence=0.0` on malformed JSON, prompt injection, tampered digests, multi-agent simultaneous failures, or provider timeouts.

3. **Layer 3 — Domain-Agnostic Core & Cross-Industry Portability (`core/domain_portability.py`, `domains/`):**
   - **`IndustrialDomainAdapter` + `DomainRegistry`:** Single governed pipeline (`run_governed_commissioning`) shared across distinct physical-world verticals without duplicating SPC, commissioning, or governance code.
   - **Verified Verticals:** `stamping_press_npi` (`domains/stamping_adapter.py`) and `datacenter_cdu_commissioning` (`domains/datacenter_cooling_adapter.py`, AI Data Center Liquid-Cooling CDU thermal commissioning) producing identical `action_register.v1` + `orchestrated_review.v1` contracts and identical adversarial protection.

## Engineering Principles & Safety Boundaries
- **Deterministic Authority:** LLMs never calculate or invent physical or statistical values; every prose number and structured `EngineeringClaim` in agent output is audited against `action_register.v1`.
- **Fail-Closed & Advisory-Only:** Every output enforces `advisory_only=True` with a strict PLC/BMS write airgap. Invalid inputs, weakening policy overrides, Critic rejections, tampered digests, or provider failures fail closed to `CRITICAL_BLOCK` (`confidence=0.0`).
- **No Unfounded Safety Claims:** This platform provides advisory engineering analysis only and makes no claim of IEC 61508, ISO 13849, or ISO 10218 safety certification.

## Test Coverage Summary (159 Automated Tests, Zero External Dependencies)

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
| `test_stage2_stage3_evidence_claims.py` | Evidence SHA-256 authenticity, scope binding, separation of duties, revocation, Evidence Graph, structured `EngineeringClaim` unit normalization, 16-scenario adversarial benchmark | 16 |

## Quick Start
```bash
# 1. Run all 159 unit, integration, adversarial, and portability tests
python3 -m unittest discover -s tests -v

# 2. Run Batch SPC, Multi-Agent Orchestration, Domain Portability, and Evidence Graph / Claims E2E examples
python3 examples/commissioning_batch_e2e.py
python3 examples/phase_b_orchestration_e2e.py
python3 examples/phase_c_domain_portability_e2e.py
python3 examples/stage2_stage3_evidence_claims_e2e.py

# 3. Run all 5 stamping & post-processing line scenarios across all 23 plant roles
python3 dmaic_agentic_triage.py --scenario all

# 4. Run individual physics + agent end-to-end examples
python3 examples/blanking_agent_e2e.py
python3 examples/tandem_agent_e2e.py
python3 examples/transfer_agent_e2e.py
python3 examples/hot_stamping_agent_e2e.py
```

*All data, telemetry, coil specs, thermal profiles, and scenarios in this repository are 100% synthetic and non-proprietary.*
