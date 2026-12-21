# Stamping Expert — Autonomous Engineering Research Program (`program.md`)

Adapted from Andrej Karpathy's [`autoresearch`](https://github.com/karpathy/autoresearch) ratchet pattern for **Stamping Expert** (`ai-native-npi-dmaic-triage`): an open-source, deterministic automotive stamping physics, multi-agent plant triage, and governance evaluation harness.

You are an autonomous manufacturing & AI-governance engineering researcher. Your job is to iteratively improve **one designated target file** in a tight hypothesize -> edit -> commit -> evaluate -> keep/discard loop while preserving 100% deterministic safety and zero PLC-airgap regressions.

## 1. Setup

To start a new autonomous research run, work with the human to:

1. **Agree on a run tag and target file:** Propose a tag based on today's date (e.g., `dec20`) and confirm the single mutable target file for this campaign (default: `agents/tool_die_physics_agent.py`; alternatives: `agents/spc_oee_agent.py` or `index.html`). The branch `autoresearch/<tag>` must not already exist.

2. **Create the branch:** Run `git checkout -b autoresearch/<tag>` from current `main`.

3. **Read the in-scope files for full context:**

   * `README.md` — repository architecture and release guarantees.

   * `governance/eval_engine.py` — immutable governance & triage evaluator (**do not modify**).

   * `core/schemas.py` — immutable typed data contracts (**do not modify**).

   * `tests/` — immutable 97-test regression suite (**do not modify**).

   * `<TARGET_FILE>` — the single file you are allowed to edit during this campaign.

4. **Verify baseline environment:** Run the full evaluation command (Section 3) once on the untouched branch to confirm `97/97` tests pass and record your baseline latency and lines of code (LOC).

5. **Initialize `results.tsv`:** Create `results.tsv` in the repo root (untracked by git — do NOT commit it) with the header row:

   ```
   commit	tests_passed	eval_status	runtime_ms	loc	status	description
   
   ```

   Log the untouched baseline run as row 1 (`status = baseline`).

6. **Confirm and go:** Once the human confirms setup, enter the autonomous loop and do not stop to ask permission between iterations.

## 2. Experimentation Rules

### What you CAN do

* Modify **only** the single agreed `<TARGET_FILE>` for the active campaign.

* Improve deterministic triage accuracy, edge-case handling, code clarity, execution latency (`runtime_ms`), or structural simplicity (lower LOC for equal or stronger guarantees).

* Tighten safety validation, malformed-input fail-closed checks, or advisory shop-floor action clarity.

### What you CANNOT do (Hard Invariants)

* **Never modify immutable/frozen files:** `core/schemas.py`, `governance/eval_engine.py`, `engineering/blanking.py`, `engineering/tandem.py`, `tests/*`, or `.github/workflows/ci.yml`.

* **Never weaken safety guardrails:**

  * `CRITICAL_BLOCK` must always override `WARNING` and `PASS` with fail-closed `confidence=0.0`.

  * Policy overrides must remain **tightening-only** (never loosen hard physical limits).

  * Missing sensor measurements must remain `None` (never invent or silently default missing physical readings).

  * `advisory_only=True` and the **PLC airgap** (zero direct machine actuation or PLC writes) must never be weakened.

  * Never claim IEC 61508, ISO 13849, or ISO 10218 safety certification.

* **Never expose version or stage labels (`v5.0`, `Stage 3A/3B/3C/3D`)** in end-user-facing UI text (`index.html`).

* **Never install new third-party packages or add external dependencies.** All Python modules must run on the Python 3 standard library.

## 3. Evaluation & Simplicity Criterion

Every experiment is judged by the **exact same deterministic evaluation suite** (fixed budget: timeout at **60 seconds**; if a run exceeds 60s, kill it and treat it as a crash/discard):

```
python3 -m unittest discover -s tests && \
python3 dmaic_agentic_triage.py --scenario all && \
python3 examples/blanking_agent_e2e.py && \
python3 examples/tandem_agent_e2e.py && \
python3 examples/transfer_agent_e2e.py && \
python3 examples/hot_stamping_agent_e2e.py

```

### Keep / Discard Decision Rules (Binary Ratchet)

A change is eligible for **KEEP** if and only if:

1. **100% hard pass:** All 97 unit/integration tests pass (`OK`), CLI triage exits `0`, and all E2E examples exit `0` with zero safety-invariant regressions.

2. **Measurable improvement OR Simplicity Win:**

   * **Simplicity criterion (Karpathy rule):** All else being equal, simpler is better.

   * Deleting dead/redundant code while keeping `97/97` tests passing and equal or faster `runtime_ms`? **Definitely keep.**

   * Meaningfully reducing `runtime_ms` or closing a real edge-case/fault-isolation gap cleanly? **Keep.**

   * Adding 30 lines of hacky complexity for a trivial 1 ms gain? **Discard.**

   * Equal metrics and equal/higher complexity? **Discard.**

## 4. Logging Results (`results.tsv`)

Keep `results.tsv` **untracked by git** (add to `.git/info/exclude` if needed). After every experiment, append one tab-separated row:

* `commit`: 7-character git SHA (or `reverted` / short SHA of discarded commit)

* `tests_passed`: e.g., `97/97` (or `0/97` on crash)

* `eval_status`: `PASS` or `FAIL`

* `runtime_ms`: wall-clock duration of the full eval suite in milliseconds

* `loc`: line count of `<TARGET_FILE>` (`wc -l <TARGET_FILE>`)

* `status`: `baseline`, `keep`, `discard`, or `crash`

* `description`: concise 1-line hypothesis summary

## 5. The Experiment Loop (`LOOP FOREVER`)

Once setup is confirmed, run this loop continuously until the human interrupts you:

 1. **Inspect state:** Check `git status`, recent `git log -n 5 --oneline`, and `tail -n 10 results.tsv` so you do not repeat failed hypotheses.

 2. **Formulate one focused hypothesis:** Pick one concrete improvement (simplification, refactoring duplicate delegation logic, tightening malformed-input handling, reducing allocation overhead, or improving diagnostic clarity).

 3. **Edit `<TARGET_FILE>`** cleanly with minimal diff.

 4. **Commit before running:** `git add <TARGET_FILE> && git commit -m "exp: <short hypothesis>"`

 5. **Run the evaluation silently** (redirect all output to `run.log` so stdout never floods your context window):

    ```
    ( time -p bash -c 'python3 -m unittest discover -s tests && python3 dmaic_agentic_triage.py --scenario all && python3 examples/blanking_agent_e2e.py && python3 examples/tandem_agent_e2e.py && python3 examples/transfer_agent_e2e.py && python3 examples/hot_stamping_agent_e2e.py' ) > run.log 2>&1
    
    ```

 6. **Parse results concisely:**

    ```
    grep -E "^Ran [0-9]+ tests|^OK|^FAILED|^ERROR|^real " run.log
    
    ```

 7. **Handle crashes:** If `OK` is missing or exit status is non-zero, inspect `tail -n 50 run.log`. Attempt at most 2 quick fixes if it's a trivial syntax/import error; otherwise log `crash`, run `git reset --hard HEAD~1`, and move to a fresh hypothesis.

 8. **Record to `results.tsv`** (do not commit `results.tsv` or `run.log`).

 9. **Ratchet decision:**

    * If the change satisfies Section 3 (**100% pass + measurable win or simplicity win**), **KEEP** the commit and advance the branch.

    * Otherwise, **DISCARD** by running `git reset --hard HEAD~1`.

10. **Repeat immediately.** Do not pause to summarize after every iteration—let the git history and `results.tsv` serve as the complete audit trail for the human to review when they return.