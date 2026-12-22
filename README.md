# Stamping Expert: Governed AI-Native Industrial Commissioning & Process Physics Platform

[![Live Interactive Demo](https://img.shields.io/badge/Live_Demo-GitHub_Pages-0ea5e9?style=for-the-badge)](https://nikhilbhoite9596.github.io/ai-native-npi-dmaic-triage/)
[![Python 3.10+ Stdlib](https://img.shields.io/badge/Python-3.10%2B_Zero_Deps-22c55e?style=for-the-badge)](#quick-start)

An **open-source, AI-native industrial engineering and NPI commissioning platform** built by **Nikhil Bhoite** (Staff Process Engineer, Stamping). Architected as a **3-layer governed platform** (Deterministic Physics, SPC, Metrology, Investigation Intelligence & Evidence Graph Core -> Multi-Provider Resilient AI Orchestration, Structured Claim Validator & Adversarial Critic -> Domain-Agnostic Portability Core), the repository runs on **Python 3 standard library only** (zero external runtime dependencies) and passes **205 automated unit, integration, metrology, assurance, investigation, and adversarial tests**.

## Architecture Overview (3-Layer Governed Stack)

1. **Layer 1 — Deterministic Engineering, Batch Evidence, Metrology, Investigation Intelligence & Audit Core (`engineering/`, `core/evidence_graph.py`, `core/audit_ledger.py`):**
   - **4 Authoritative Stamping & Laser Physics Engines:** `blanking.py`, `tandem.py`, `transfer.py`, and `hot_stamping.py` (delegated exclusively by `agents/tool_die_physics_agent.py` with tightening-only policy overrides and `CalculationProvenance`).
   - **Batch SPC & Statistical Hardening (`engineering/spc.py`):**
     - Strict fail-closed CSV parser (rejects duplicate headers, ambiguous columns, unit mismatches, non-monotonic timestamps, booleans, non-finite values, and `<2` rows).
     - I-MR control chart math ($\hat{\sigma}_{\text{within}} = \overline{MR}/1.128$, Moving Range control-limit evaluation $MR_i > UCL_{MR} = 3.267\,\overline{MR}$, overall $s$ for $P_p/P_{pk}$ with `ppk_pass_min` enforcement), stability-first capability classification (`validated_capability` vs. `descriptive_only_unstable` vs. `underpowered_sample` vs. `indeterminate_zero_variance`), policy-versioned Nelson Rules 1–8, and distributional diagnostics (skewness $g_1$, excess kurtosis $g_2$, exact Jarque-Bera $\chi^2_2$ p-value, lag-1 autocorrelation $r_1$, Wheeler zero-MR gauge resolution check downgrading capability to `provisional_measurement_uncertainty`, optional strict negative lag-1 autocorrelation flagging via `strict_spc_policy()`, direct Gage R&R coupling into SPC capability classification, and full `policy_profile_id` + `policy_flags` visibility in every commissioning report).
   - **Metrology Uncertainty, AIAG MSA Gage R&R & Capability CIs (`engineering/metrology_uncertainty.py`):**
     - Balanced AIAG MSA 4th Ed. Average-and-Range Gage R&R (`evaluate_gage_rr`) computing EV, AV, PV, `%Study Variation`, `%Tolerance`, and `ndc` using authoritative ASTM E2587 $d_2$ ($K_1$) and AIAG MSA 4th Ed. Table C $d_2^*$ ($g=1$, $K_2$ and $K_3$, $m=2..25$, fail-closed outside range), with explicit separation of `%Tolerance` vs. `%Study Variation` acceptance policies (`acceptance_basis="tolerance"|"study_variation"|"both"`).
     - Two-sided capability confidence intervals (`compute_capability_confidence_intervals`) for $C_p$ (exact regularized incomplete gamma chi-square inversion with dynamic confidence level and confidence-level-agnostic `cp_lcl`/`cp_ucl`/`cpk_lcl`/`cpk_ucl`/`ppk_lcl`/`ppk_ucl` properties) and $C_{pk}$ (Bissell / Zhang-Stenback-Wardrop), flagging small-sample borderline $C_{pk}$ when the lower bound falls below policy minimum.
   - **Stage 8 — Engineering Investigation Intelligence (`engineering/investigation.py`, `investigation_report.v1`):**
     - 7-layer deterministic investigation engine (`run_engineering_investigation`) spanning Production Context, Batch SPC, AIAG MSA Metrology, Deterministic Physics, Material Context, Evidence Graph, and Epistemic Governance.
     - Enforces a strict **5-bucket epistemic firewall** separating `ConfirmedFact`, `StatisticalObservation`, `CalculatedPrediction`, `UnverifiedHypothesis`, and `RecommendedInvestigation`, automatically prioritizing metrology containment when Gage R&R confounds process drift, enforcing `APPROVED_MODEL_REGISTRY` provenance, PLC/BMS write airgap regex checks, SHA-256 `audit_digest_sha256`, and independent `validate_investigation_epistemic_integrity()` auditing.
   - **Evidence Authenticity, Human Approval Governance, Evidence Graph & Hash-Chained Ledger (`engineering/commissioning.py`, `core/evidence_graph.py`, `core/audit_ledger.py`):**
     - 3-state commissioning gate (`PASS`, `REVIEW_REQUIRED`, `CRITICAL_BLOCK`), frozen `action_register.v1` contract with SHA-256 audit digests, future-dated calibration blocking, universal `raw_content` SHA-256 integrity binding across all evidence artifact types (`spec_sheet`, `calibration_record`, `batch_telemetry_csv`), strict separation of `SOURCE_METADATA_PRESENT` vs. independent `SOURCE_AUTHENTICATED` (gating `ENGINEERING_VALIDATED` strictly on verified source authentication while labeling unauthenticated passing artifacts `ENGINEERING_VALIDATED_UNAUTHENTICATED_SOURCE`), equipment/part scope binding, and strict authenticity mode (`require_evidence_authenticity=True`).
     - Authorized human sign-off (`record_human_signoff`) enforcing mandatory case-insensitive separation of duties (`requested_by_id` required, `requested_by_id != approver_id`), verified packet evidence references, append-only `signoff_history` bound to `register_digest_at_signoff`, `revoke_human_signoff`, and hard block on `APPROVED` over `CRITICAL_BLOCK`.
     - Auditable `EngineeringEvidenceGraph` (`evidence_graph.v1`) with complete diamond-DAG upstream/downstream path enumeration + transitive reachability in `explain_conclusion()`, plus append-only SHA-256 hash-chained `AuditLedger` (`audit_ledger.v1`) with strict 64-char hex digest validation and external HMAC-SHA256 anchor checkpoints (`create_hmac_anchor_checkpoint`, `verify_ledger_against_anchor`).

2. **Layer 2 — Resilient Multi-Agent Orchestration, Structured Claim Validator & Adversarial Governance (`orchestration/`, `governance/adversarial_eval.py`):**
   - **Provider-Agnostic LLM Adapters & Circuit-Breaker Resilience (`orchestration/llm_adapter.py`, `orchestration/provider_resilience.py`):** Zero-dependency REST adapters for **Gemini**, **OpenAI**, and **Anthropic** (API keys read from env vars), wrapped by thread-safe `ResilientLLMProvider` (`threading.RLock`, single-probe `HALF_OPEN` reservation under high concurrency, bounded deterministic retries on transient faults only, immediate fail-fast on permanent auth/config/4xx errors, `CLOSED`/`OPEN`/`HALF_OPEN` circuit breaker, call telemetry), plus `DeterministicGroundedMockProvider` and `AdversarialFaultInjectionProvider`.
   - **Structured `EngineeringClaim` Validator & Independent Deterministic Critic (`orchestration/claim_validator.py`, `orchestration/multi_agent.py`):** Validates typed `EngineeringClaim` objects with deterministic unit-conversion equivalence (`90 % == 0.9 ratio`, `150 um == 0.15 mm`, `2.5 kN == 2500 N`), `APPROVED_MODEL_REGISTRY` provenance validation, scientific-notation spoof detection, prompt-injection detection, and canonical `register.audit_digest_sha256` verification inside `DeterministicGovernanceCritic` (`orchestrated_review.v1`).
   - **Adversarial Zero-Hallucination Benchmark (`governance/adversarial_eval.py`):** 10-scenario Phase B baseline (`run_adversarial_benchmark`) and 16-scenario extended benchmark (`run_extended_adversarial_benchmark`) verifying **0 unsupported numerical claims escaped**, **0 `CRITICAL_BLOCK` downgrades escaped**, **0 PLC airgap breaches escaped**, and fail-closed `confidence=0.0` on malformed JSON, prompt injection, tampered digests, multi-agent simultaneous failures, or provider timeouts.

3. **Layer 3 — Domain-Agnostic Core & N-Vertical Cross-Industry Portability (`core/domain_portability.py`, `domains/`):**
   - **`IndustrialDomainAdapter` + `DomainRegistry`:** Single governed pipeline (`run_governed_commissioning`) shared across distinct physical-world verticals without duplicating SPC, commissioning, or governance code.
   - **3 Verified Industrial Verticals:** `stamping_press_npi` (`domains/stamping_adapter.py`), `datacenter_cdu_commissioning` (`domains/datacenter_cooling_adapter.py`), and `ev_battery_cell_formation` (`domains/battery_cell_adapter.py`) producing identical `action_register.v1` + `orchestrated_review.v1` contracts and identical adversarial protection.

## Engineering Principles & Safety Boundaries
- **Deterministic Authority:** LLMs never calculate or invent physical or statistical values; every prose number and structured `EngineeringClaim` in agent output is audited against `action_register.v1`.
- **Fail-Closed & Advisory-Only:** Every output enforces `advisory_only=True` with a strict PLC/BMS write airgap. Invalid inputs, weakening policy overrides, Critic rejections, tampered digests, or provider failures fail closed to `CRITICAL_BLOCK` (`confidence=0.0`).
- **No Unfounded Safety Claims:** This platform provides advisory engineering analysis only and makes no claim of IEC 61508, ISO 13849, or ISO 10218 safety certification.

## Test Coverage Summary (205 Automated Tests, Zero External Dependencies)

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
| `test_stage7_1_assurance_closure.py` | Evidence `SOURCE_METADATA_PRESENT` vs. independent `SOURCE_AUTHENTICATED`, 20-thread `HALF_OPEN` single-probe circuit breaker, diamond DAG full path enumeration, 64-char hex ledger validation, exact NIST-verified $\chi^2$ quantiles & dynamic CI, AIAG MSA 4th Ed. Gage R&R reference benchmarks | 11 |
| `test_stage7_engineering_assurance.py` | Authoritative $d_2$ table, `%Tol` vs `%SV` separation, exact $C_p$ CI, `%`/ratio conversion & model registry, strict autocorrelation & Gage R&R SPC coupling, universal SHA-256 verification, mandatory SoD, transitive Evidence Graph lineage, HMAC ledger anchors, thread-safe permanent-error resilience | 14 |
| `test_stage8_investigation_intelligence.py` | V4.2 AIAG Table C $d_2^*$ closure, neutral CI properties, SPC policy-flag visibility, Stage 8 7-layer investigation intelligence, 5-bucket epistemic firewall, confounded MSA prioritization, tampered digest detection | 7 |
| `test_stages4_5_6_principal_hardening.py` | Hash-chained `AuditLedger`, `ResilientLLMProvider` circuit breaker, AIAG MSA Gage R&R, 95% Capability CIs, EV Battery 3rd industrial vertical | 14 |

## Quick Start
```bash
# 1. Run all 205 unit, integration, metrology, investigation, adversarial, and portability tests
python3 -m unittest discover -s tests -v

# 2. Run End-to-End Commissioning, Multi-Agent, Portability, Evidence Graph, Audit & Investigation Examples
python3 examples/commissioning_batch_e2e.py
python3 examples/phase_b_orchestration_e2e.py
python3 examples/phase_c_domain_portability_e2e.py
python3 examples/stage2_stage3_evidence_claims_e2e.py
python3 examples/principal_audit_e2e.py
python3 examples/stage8_investigation_e2e.py

# 3. Run all 5 stamping & post-processing line scenarios across all 23 plant roles
python3 dmaic_agentic_triage.py --scenario all
```

*All data, telemetry, coil specs, thermal profiles, and scenarios in this repository are 100% synthetic and non-proprietary.*
