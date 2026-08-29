#!/usr/bin/env python3
"""
mutation_check.py — Machine-verified mutation testing for GA-protocol error-path matrix rows.

Stdlib only.

Prerequisite: the working tree must be clean for every target source file listed in
reports/audits/mutation_registry.toml.  This script applies a code mutation, runs the
associated test, then restores the file via ``git checkout``.  Uncommitted changes to any
target file will be silently destroyed.  A pre-flight guard aborts before any mutation is
applied if a target file is dirty.

1. Reads reports/audits/mutation_registry.toml
2. For each registered mutation:
   - Pre-flight: abort if target file is dirty in the working tree
   - Runs baseline pytest (must PASS)
   - Applies code mutation in target source file
   - Runs pytest against mutated code (must FAIL — verifying non-vacuous test)
   - Restores target source file via git checkout
   - Runs post-restoration pytest (must PASS)
   - Writes evidence JSON to reports/audits/mutation_evidence/mutation_<row_id>.json
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomllib  # type: ignore[import]
    except ImportError:
        import tomli as tomllib  # type: ignore[import,no-redef]

ROOT = Path(__file__).resolve().parent.parent
REGISTRY_PATH = ROOT / "reports" / "audits" / "mutation_registry.toml"
EVIDENCE_DIR = ROOT / "reports" / "audits" / "mutation_evidence"


def _resolve_python() -> str:
    venv = ROOT / ".venv" / "bin" / "python"
    return str(venv) if venv.is_file() else "python3"


def _run_test(test_node: str) -> tuple[bool, str]:
    cmd = [_resolve_python(), "-m", "pytest", test_node, "-q"]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
        return (r.returncode == 0), (r.stdout + r.stderr)[-500:]
    except Exception as e:
        return False, str(e)


def _git_checkout(file_path: Path) -> None:
    subprocess.run(["git", "checkout", str(file_path)], cwd=ROOT, check=True, capture_output=True)


def _is_working_tree_clean(exclude_patterns: tuple[str, ...] = ("data/case_packs",)) -> bool:
    """Return True if no tracked/untracked files are modified (excluding known noise)."""
    r = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True)
    for line in r.stdout.splitlines():
        path = line[3:].strip()
        if any(path.startswith(p) for p in exclude_patterns):
            continue
        return False
    return True


def run_mutation(row_id: str, entry: dict) -> dict:
    target_path = ROOT / entry["target_file"]
    test_node = entry["test_node"]
    orig_snippet = entry["original_snippet"]
    mut_snippet = entry["mutated_snippet"]

    print(f"\n── Running mutation check for {row_id} ({entry['title']}) ──")

    # 0. Pre-flight: abort if working tree is dirty (prevents silent destruction of uncommitted work)
    if not _is_working_tree_clean():
        print(f"  ❌ Working tree is dirty — commit or stash before running mutation check")
        return {"row_id": row_id, "status": "DIRTY_TREE", "detail": "working tree is not clean"}

    # 1. Ensure baseline clean state & pass
    _git_checkout(target_path)
    base_ok, base_out = _run_test(test_node)
    if not base_ok:
        print(f"  ❌ Baseline test FAILED prior to mutation: {test_node}")
        return {"row_id": row_id, "status": "BASELINE_FAIL", "detail": base_out}
    print("  ✓ Baseline test PASS")

    # 2. Apply mutation
    content = target_path.read_text(encoding="utf-8")
    if orig_snippet not in content:
        print(f"  ❌ Original snippet not found in {target_path}")
        return {"row_id": row_id, "status": "SNIPPET_MISSING", "detail": f"Snippet '{orig_snippet[:40]}...' not found"}

    mutated_content = content.replace(orig_snippet, mut_snippet, 1)
    target_path.write_text(mutated_content, encoding="utf-8")

    # 3. Run mutated test (must FAIL)
    mut_ok, mut_out = _run_test(test_node)
    
    # Always restore code immediately
    _git_checkout(target_path)

    if mut_ok:
        print(f"  ❌ Mutation SURVIVED (test passed despite mutation): {test_node}")
        return {"row_id": row_id, "status": "MUTATION_SURVIVED", "detail": "Test passed with mutated code"}
    print("  ✓ Mutation KILLED (test failed as expected)")

    # 4. Verify post-restore test (must PASS)
    post_ok, post_out = _run_test(test_node)
    if not post_ok:
        print(f"  ❌ Post-restore test FAILED: {test_node}")
        return {"row_id": row_id, "status": "POST_RESTORE_FAIL", "detail": post_out}
    print("  ✓ Post-restoration test PASS")

    evidence = {
        "row_id": row_id,
        "title": entry["title"],
        "target_file": entry["target_file"],
        "test_node": test_node,
        "mutation_desc": entry["mutation_desc"],
        "status": "MUTATION_KILLED",
        "timestamp": datetime.now().isoformat(),
    }

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    ev_path = EVIDENCE_DIR / f"mutation_{row_id}.json"
    ev_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"  ✓ Evidence recorded to {ev_path.relative_to(ROOT)}")
    return evidence


def main() -> int:
    parser = argparse.ArgumentParser(description="GA Readiness Mutation Verifier")
    parser.add_argument("--row", type=str, help="Single row ID (e.g. row4)")
    args = parser.parse_args()

    if not REGISTRY_PATH.is_file():
        print(f"FATAL: registry missing at {REGISTRY_PATH}")
        return 1

    with open(REGISTRY_PATH, "rb") as f:
        data = tomllib.load(f)

    mutations = data.get("mutation", {})
    if args.row:
        if args.row not in mutations:
            print(f"Row {args.row} not found in registry")
            return 1
        items = {args.row: mutations[args.row]}
    else:
        items = mutations

    results = []
    all_passed = True
    for row_id, entry in items.items():
        res = run_mutation(row_id, entry)
        results.append(res)
        if res.get("status") != "MUTATION_KILLED":
            all_passed = False

    print("\n" + "=" * 50)
    if all_passed:
        print(f"✓ All {len(results)} mutation check(s) KILLED successfully.")
        return 0
    else:
        print(f"❌ Mutation verification FAILED ({sum(1 for r in results if r.get('status') != 'MUTATION_KILLED')} failed).")
        return 1


if __name__ == "__main__":
    sys.exit(main())
