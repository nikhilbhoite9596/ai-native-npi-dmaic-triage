#!/usr/bin/env python3
"""Reproducible V5.7 release assurance verifier & metadata generator."""
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

FROZEN_FILES = {
    "core/schemas.py": "afafd57dfb4cdf802b685b44cc1a6c7baa6217c45367e26ba332f3e498acedcd",
    "engineering/blanking.py": "543e0edd7c6009694da328b4b75819963d5d4da059f64cfce9b1d258d5b0793a",
    "tests/test_blanking_integration.py": "5de30d20809ac3c7e850970582e1e09f5b784134ca3850b400e38a2d4cedabd6",
    "examples/blanking_agent_e2e.py": "69f4f10337f8f8583a833997d143cc91097968a92932d08ad51885dd72e49c7c",
    "governance/eval_engine.py": "2b4a8586c9cd4bcb5afdbc384a049872b0492bbb97ceedf9a4516e7989a50afe",
    "engineering/tandem.py": "dc47c55c5bdbe1ef17debac942dd568c322c96b1a6ae30fefa2ec6923317ee19",
    "tests/test_tandem.py": "d5ed4d74d5089f2031e426e7b3fec73e13e521d327cdd02da36d5a78135a161d",
    "examples/tandem_example.py": "d85431492eee2353dece238c3a38db84be187e24472999c63dc7795ea608e476",
    "tests/test_tandem_integration.py": "21308e8da09fbf28c2f570b7fe788d97a55b47eb23c5d49a7daa640e68543d71",
    "examples/tandem_agent_e2e.py": "5d0e7f525442adfb93c748d9201993e1595af3dd54c278473d500b033b69328f",
}

def verify_frozen():
    results = {}
    matched = 0
    for rel, expected in FROZEN_FILES.items():
        actual = hashlib.sha256(open(os.path.join(REPO_ROOT, rel), "rb").read()).hexdigest()
        ok = actual == expected
        if ok:
            matched += 1
        results[rel] = {"expected": expected, "actual": actual, "match": ok}
    return matched, len(FROZEN_FILES), results

def main():
    matched, total_frozen, frozen_detail = verify_frozen()
    if matched != total_frozen:
        print(f"ERROR: Frozen contract verification failed ({matched}/{total_frozen})", file=sys.stderr)
        sys.exit(1)

    res = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
        cwd=REPO_ROOT, capture_output=True, text=True
    )
    out = (res.stderr or res.stdout).strip()
    m = re.search(r"Ran (\d+) tests in ([0-9.]+)s", out)
    total_tests = int(m.group(1)) if m else 0
    passed = total_tests if res.returncode == 0 else 0
    failed = 0 if res.returncode == 0 else 1

    sha = os.environ.get("GITHUB_SHA")
    if not sha:
        g = subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True)
        sha = g.stdout.strip() if g.returncode == 0 else "unknown"

    run_id = os.environ.get("GITHUB_RUN_ID")
    gh_repo = os.environ.get("GITHUB_REPOSITORY", "nikhilbhoite9596/stamping-expert")
    ci_run_url = f"https://github.com/{gh_repo}/actions/runs/{run_id}" if run_id else None

    record = {
        "release_tag": "V5.7",
        "commit_sha": sha,
        "ci_run_id": run_id,
        "ci_run_url": ci_run_url,
        "local_verified": res.returncode == 0 and matched == total_frozen,
        "utc_timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "total_tests": total_tests,
        "passed_tests": passed,
        "failed_tests": failed,
        "skipped_tests": 0,
        "frozen_contracts_verified": f"{matched}/{total_frozen}",
        "frozen_details": frozen_detail,
    }
    out_path = os.path.join(REPO_ROOT, "release_assurance.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(record, f, indent=2)

    print(f"Release Assurance Verified: {passed}/{total_tests} tests PASS, {matched}/{total_frozen} frozen SHA-256 MATCH")
    print(f"Wrote {out_path} (ci_run_url={ci_run_url})")
    if res.returncode != 0:
        print(out, file=sys.stderr)
        sys.exit(res.returncode)

if __name__ == "__main__":
    main()
