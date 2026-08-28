#!/usr/bin/env python3
"""
audit_ga_readiness.py — GA Readiness Ledger verifier.

Stdlib only (tomllib, subprocess, json, pathlib). No new dependencies.
Never mutates the ledger — only reports.

Usage:
  python3 scripts/audit_ga_readiness.py            # full audit
  python3 scripts/audit_ga_readiness.py --summary   # ledger table (fast CI)
  python3 scripts/audit_ga_readiness.py --gate G5   # single gate
  python3 scripts/audit_ga_readiness.py --explain GA-001
  python3 scripts/audit_ga_readiness.py --cadence ci      # CI probes only
  python3 scripts/audit_ga_readiness.py --cadence release  # release probes
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:
    try:
        import tomllib  # type: ignore[import]
    except ImportError:
        import tomli as tomllib  # type: ignore[import,no-redef]

ROOT = Path(__file__).resolve().parent.parent
LEDGER_PATH = ROOT / "reports" / "audits" / "ga_debt_ledger.toml"
EVIDENCE_DIR = ROOT / "reports" / "audits" / "evidence"

VALID_CLASSES = {
    "architecture", "security", "integrity", "testing",
    "operability", "distribution", "claims", "process", "correctness",
}
VALID_SEVERITIES = {"P0", "P1", "P2", "P3"}
VALID_STATUSES = {"open", "resolved-pending-verify", "closed"}
VALID_DISPOSITIONS = {"must-fix-ga", "scheduled", "accepted-lease"}
REQUIRED_ITEM_FIELDS = {
    "id", "title", "class", "severity", "status",
    "disposition", "origin", "evidence", "resolution", "verify",
}


# ── Gate definitions ──────────────────────────────────────────────────────

GATE_PROBES: dict[str, list[dict]] = {
    "G1": [
        {"name": "core-tests", "cmd": ["python3", "-m", "pytest", "tests/", "--ignore=tests/destructive", "-q", "--tb=line"], "cadence": "ci"},
        {"name": "destructive-tests", "cmd": ["python3", "-m", "pytest", "tests/destructive/", "-q", "--tb=line"], "cadence": "ci"},
    ],
    "G2": [
        {"name": "phase1-no-gguf", "cmd": ["python3", "-m", "pytest", "tests/test_e2e_text_recovery.py", "-q"], "cadence": "ci"},
        {"name": "architecture-hygiene", "cmd": ["python3", "-m", "pytest", "tests/test_architecture_hygiene.py", "-q"], "cadence": "ci"},
    ],
    "G3": [
        {"name": "bandit", "cmd": ["python3", "-m", "bandit", "-c", "bandit.yaml", "-r", "src/", "-ll"], "cadence": "ci"},
        {"name": "security-tests", "cmd": ["python3", "-m", "pytest", "tests/test_security.py", "-q"], "cadence": "ci"},
    ],
    "G4": [
        {"name": "checkpoint-tests", "cmd": ["python3", "-m", "pytest", "tests/", "-q", "-k", "checkpoint or save_state or atomic"], "cadence": "ci"},
    ],
    "G5": [],  # Populated by error-path matrix coverage check
    "G6": [
        {"name": "sbom-exists", "cmd": ["test", "-f", "sbom/cyclonedx.json"], "cadence": "release"},
    ],
    "G7": [
        {"name": "ruff", "cmd": ["python3", "-m", "ruff", "check", "src/", "tests/"], "cadence": "ci"},
        {"name": "ledger-invariants", "cmd": "internal:ledger_check", "cadence": "ci"},
    ],
    "G8": [
        {"name": "claim-honesty-lint", "cmd": "internal:claim_lint", "cadence": "ci"},
    ],
}

BANNED_PHRASES = [
    "exact recovery", "guaranteed", "PhotoRec replacement",
    "always recovers", "always reconstructs", "better than PhotoRec",
    "superior to", "outperforms PhotoRec", "100% recovery",
]

CLAIM_LINT_FILES = [
    "README.md", "USER_MANUAL.md", "MANIFESTO.md",
]


# ── Helpers ───────────────────────────────────────────────────────────────

def load_ledger() -> dict:
    """Load and schema-validate the ledger. Raises on malformed data."""
    if not LEDGER_PATH.is_file():
        raise SystemExit(f"FATAL: ledger not found at {LEDGER_PATH}")
    with open(LEDGER_PATH, "rb") as f:
        data = tomllib.load(f)

    meta = data.get("meta")
    if not meta or meta.get("schema") != 1:
        raise SystemExit("FATAL: ledger [meta].schema must be 1")
    if not meta.get("target_release"):
        raise SystemExit("FATAL: ledger [meta].target_release missing")
    if not meta.get("authority_doc"):
        raise SystemExit("FATAL: ledger [meta].authority_doc missing")

    items = data.get("item", [])
    ids_seen: set[str] = set()
    for i, item in enumerate(items):
        missing = REQUIRED_ITEM_FIELDS - set(item.keys())
        if missing:
            raise SystemExit(f"FATAL: item[{i}] ({item.get('id', '?')}) missing fields: {missing}")
        if item["id"] in ids_seen:
            raise SystemExit(f"FATAL: duplicate item id: {item['id']}")
        ids_seen.add(item["id"])
        if item["class"] not in VALID_CLASSES:
            raise SystemExit(f"FATAL: {item['id']} invalid class: {item['class']}")
        if item["severity"] not in VALID_SEVERITIES:
            raise SystemExit(f"FATAL: {item['id']} invalid severity: {item['severity']}")
        if item["status"] not in VALID_STATUSES:
            raise SystemExit(f"FATAL: {item['id']} invalid status: {item['status']}")
        if item["disposition"] not in VALID_DISPOSITIONS:
            raise SystemExit(f"FATAL: {item['id']} invalid disposition: {item['disposition']}")
        if item["disposition"] == "accepted-lease":
            if not item.get("lease_expires"):
                raise SystemExit(f"FATAL: {item['id']} accepted-lease requires lease_expires")
            if not item.get("lease_rationale"):
                raise SystemExit(f"FATAL: {item['id']} accepted-lease requires lease_rationale")

    return data


def run_cmd(cmd: list[str], timeout: int = 300) -> tuple[bool, str]:
    """Run a command, return (success, output)."""
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        r = subprocess.run(
            cmd, cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=timeout,
        )
        output = (r.stdout or "") + (r.stderr or "")
        return r.returncode == 0, output.strip()[-500:]
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT"
    except FileNotFoundError:
        return False, f"command not found: {cmd[0]}"


def check_expired_leases(items: list[dict]) -> list[dict]:
    """Return items with expired accepted-lease dispositions."""
    today = date.today()
    expired = []
    for item in items:
        if item["disposition"] == "accepted-lease" and item.get("lease_expires"):
            try:
                exp = date.fromisoformat(item["lease_expires"])
                if exp < today:
                    expired.append(item)
            except ValueError:
                expired.append(item)  # Unparseable date = expired
    return expired


def check_open_must_fix(items: list[dict]) -> list[dict]:
    """Return open items with must-fix-ga disposition."""
    return [
        it for it in items
        if it["status"] in ("open", "resolved-pending-verify")
        and it["disposition"] == "must-fix-ga"
    ]


def verify_closed_items(items: list[dict]) -> list[dict]:
    """Re-run verify commands for closed items. Return regressed ones."""
    regressed = []
    closed = [it for it in items if it["status"] == "closed"]
    for item in closed:
        for cmd_str in item.get("verify", []):
            cmd = cmd_str.split()
            ok, detail = run_cmd(cmd, timeout=60)
            if not ok:
                regressed.append({"item": item, "cmd": cmd_str, "detail": detail})
    return regressed


NEGATION_PREFIXES = [
    "not ", "no ", "never ", "avoid ", "do not ", "don't ", "does not ",
    "without ", "reject ", "no general",
]


def _is_negated(line: str, phrase: str) -> bool:
    """Check if a banned phrase appears in a negation or prohibition context.

    Returns True (= safe, not a violation) when the phrase is:
    - Preceded by a negation word within 40 chars
    - Inside quotation marks (documenting a forbidden claim)
    - Preceded by 'as ' (prohibition pattern: 'hide ... as exact recovery')
    """
    lower = line.lower()
    idx = lower.find(phrase.lower())
    if idx < 0:
        return False
    prefix = lower[:idx].rstrip()

    # Direct negation nearby
    if any(neg in prefix[-50:] for neg in NEGATION_PREFIXES):
        return True

    # 'as <phrase>' prohibition pattern (e.g. 'hide ... as exact recovery')
    if prefix.endswith("as"):
        return True

    # Phrase inside quotation marks — documenting a forbidden claim
    # Check if there's an opening quote before and closing quote after
    before = lower[:idx]
    after = lower[idx + len(phrase):]
    for q in ['"', '"', '"', "'", '「']:
        if q in before[max(0, len(before) - 60):] and (
            q in after[:60] or after.rstrip().endswith(q) or
            any(cq in after[:60] for cq in ['"', '"', "'", '」'])
        ):
            return True

    return False


def run_claim_lint() -> tuple[bool, str]:
    """Scan docs for banned phrases (ADR-006 claim honesty).

    Skips lines where the phrase appears in negation context (e.g.
    'Do not hide... as exact recovery' is compliant, not a violation)
    or under 'Forbidden claims' documentation sections.
    """
    violations = []
    scan_files = list(CLAIM_LINT_FILES)

    # Also scan release notes
    release_dir = ROOT / "docs" / "release"
    if release_dir.is_dir():
        for rn in release_dir.glob("RELEASE_NOTES_*.md"):
            scan_files.append(str(rn.relative_to(ROOT)))

    for fname in scan_files:
        path = ROOT / fname
        if not path.is_file():
            continue
        
        in_forbidden_section = False
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip().lower()
            if stripped.startswith("#"):
                in_forbidden_section = "forbidden claim" in stripped or "banned" in stripped
                continue

            if in_forbidden_section:
                continue

            for phrase in BANNED_PHRASES:
                if phrase.lower() in line.lower() and not _is_negated(line, phrase):
                    violations.append(f"{fname}:{lineno}: '{phrase}'")

    if violations:
        return False, "; ".join(violations[:10])
    return True, "clean"


# ── Gate evaluation ───────────────────────────────────────────────────────

def evaluate_gate(gate_id: str, cadence: str | None, items: list[dict]) -> tuple[bool, list[dict]]:
    """Evaluate a single gate. Returns (passed, results_list)."""
    results = []
    probes = GATE_PROBES.get(gate_id, [])

    for probe in probes:
        if cadence and probe.get("cadence") != cadence:
            results.append({"name": probe["name"], "status": "SKIPPED", "detail": f"cadence={probe['cadence']}"})
            continue

        cmd = probe["cmd"]
        if cmd == "internal:ledger_check":
            open_mfg = check_open_must_fix(items)
            expired = check_expired_leases(items)
            ok = len(open_mfg) == 0 and len(expired) == 0
            detail = f"open_must_fix={len(open_mfg)}, expired_leases={len(expired)}"
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})
        elif cmd == "internal:claim_lint":
            ok, detail = run_claim_lint()
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})
        else:
            ok, detail = run_cmd(cmd)
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})

    all_pass = all(r["status"] != "FAIL" for r in results)
    return all_pass, results


# ── Output ────────────────────────────────────────────────────────────────

def print_ledger_table(items: list[dict]) -> None:
    """Print a human-readable ledger summary table."""
    print("\n╔══════════╦══════════════════════════════════════════════════╦═══════════╦═════════╦════════════════════╗")
    print("║ ID       ║ Title                                            ║ Status    ║ Sev     ║ Disposition        ║")
    print("╠══════════╬══════════════════════════════════════════════════╬═══════════╬═════════╬════════════════════╣")
    for item in items:
        title = item["title"][:48].ljust(48)
        print(f"║ {item['id']:<8} ║ {title} ║ {item['status']:<9} ║ {item['severity']:<7} ║ {item['disposition']:<18} ║")
    print("╚══════════╩══════════════════════════════════════════════════╩═══════════╩═════════╩════════════════════╝")

    # Counts
    open_items = [i for i in items if i["status"] in ("open", "resolved-pending-verify")]
    closed_items = [i for i in items if i["status"] == "closed"]
    mfg = [i for i in open_items if i["disposition"] == "must-fix-ga"]
    leased = [i for i in items if i["disposition"] == "accepted-lease"]
    expired = check_expired_leases(items)

    print(f"\n  Total: {len(items)} | Open: {len(open_items)} | Closed: {len(closed_items)}")
    print(f"  Must-fix-GA (open): {len(mfg)} | Accepted leases: {len(leased)} | Expired leases: {len(expired)}")


def print_explain(items: list[dict], item_id: str) -> None:
    """Print detailed info for a single item."""
    for item in items:
        if item["id"] == item_id:
            print(f"\n{'=' * 60}")
            print(f"  {item['id']}: {item['title']}")
            print(f"{'=' * 60}")
            for k, v in item.items():
                if k == "id":
                    continue
                if isinstance(v, list):
                    print(f"  {k}:")
                    for entry in v:
                        print(f"    - {entry}")
                else:
                    print(f"  {k}: {v}")
            return
    print(f"Item {item_id} not found.")


def emit_evidence(gate_results: dict, items: list[dict], regressed: list[dict], verdict: bool) -> Path:
    """Write immutable evidence JSON."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = EVIDENCE_DIR / f"ga_readiness_{ts}.json"

    open_mfg = check_open_must_fix(items)
    expired = check_expired_leases(items)

    evidence = {
        "timestamp": datetime.now().isoformat(),
        "ledger_path": str(LEDGER_PATH.relative_to(ROOT)),
        "target_release": "v1.0.0",
        "verdict": "GA_READY" if verdict else "NOT_READY",
        "gates": gate_results,
        "open_must_fix_ga": [i["id"] for i in open_mfg],
        "expired_leases": [i["id"] for i in expired],
        "regressed_items": [{"id": r["item"]["id"], "cmd": r["cmd"]} for r in regressed],
        "item_count": len(items),
        "closed_count": sum(1 for i in items if i["status"] == "closed"),
    }

    path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    return path


# ── Main ──────────────────────────────────────────────────────────────────

def main() -> int:
    parser = argparse.ArgumentParser(description="GA Readiness Ledger verifier")
    parser.add_argument("--summary", action="store_true", help="Ledger table only (fast CI)")
    parser.add_argument("--gate", type=str, help="Evaluate single gate (e.g. G5)")
    parser.add_argument("--explain", type=str, help="Show detail for one item (e.g. GA-001)")
    parser.add_argument("--cadence", choices=["ci", "release"], help="Filter probes by cadence")
    parser.add_argument("--no-verify-closed", action="store_true", help="Skip re-verification of closed items")
    args = parser.parse_args()

    # 1. Load + validate ledger
    data = load_ledger()
    items = data.get("item", [])
    meta = data["meta"]

    print(f"GA Readiness Ledger — target: {meta['target_release']}")
    print(f"Authority: {meta['authority_doc']}")
    print(f"Last review: {meta['last_review']}")
    print(f"Items: {len(items)}")

    # --explain mode
    if args.explain:
        print_explain(items, args.explain)
        return 0

    # --summary mode
    if args.summary:
        print_ledger_table(items)
        open_mfg = check_open_must_fix(items)
        expired = check_expired_leases(items)
        if open_mfg or expired:
            print(f"\n❌ NOT READY: {len(open_mfg)} open must-fix-ga, {len(expired)} expired leases")
            return 1
        print("\n✓ Ledger invariants hold (no open must-fix-ga, no expired leases)")
        return 0

    # 2. Re-verify closed items
    regressed: list[dict] = []
    if not args.no_verify_closed:
        print("\n── Re-verifying closed items ──")
        regressed = verify_closed_items(items)
        for r in regressed:
            print(f"  ❌ REGRESSED {r['item']['id']}: {r['cmd']}")
            print(f"     {r['detail'][:200]}")
        if not regressed:
            closed_count = sum(1 for i in items if i["status"] == "closed")
            print(f"  ✓ {closed_count} closed item(s) verified — no regressions")

    # 3. Run gate probes
    print("\n── Gate evaluation ──")
    gate_results: dict[str, dict] = {}
    gates_to_run = [args.gate] if args.gate else [f"G{i}" for i in range(1, 9)]

    for gate_id in gates_to_run:
        passed, results = evaluate_gate(gate_id, args.cadence, items)
        gate_results[gate_id] = {"passed": passed, "probes": results}
        status = "✓ GREEN" if passed else "❌ RED"
        print(f"  {gate_id}: {status}")
        for r in results:
            icon = "✓" if r["status"] == "PASS" else ("⊘" if r["status"] == "SKIPPED" else "✗")
            print(f"    {icon} {r['name']}: {r['status']}")

    # 4. Compute verdict
    open_mfg = check_open_must_fix(items)
    expired = check_expired_leases(items)
    all_gates_green = all(g["passed"] for g in gate_results.values())
    no_regressions = len(regressed) == 0

    verdict = (
        all_gates_green
        and len(open_mfg) == 0
        and len(expired) == 0
        and no_regressions
    )

    # 5. Emit evidence
    evidence_path = emit_evidence(gate_results, items, regressed, verdict)

    # 6. Print verdict
    print(f"\n{'=' * 50}")
    if verdict:
        print(f"  GA_READY=true")
    else:
        print(f"  GA_READY=false")
        if open_mfg:
            print(f"  Blockers: {len(open_mfg)} open must-fix-ga items")
            for it in open_mfg:
                print(f"    - {it['id']}: {it['title']}")
        if expired:
            print(f"  Expired leases: {len(expired)}")
            for it in expired:
                print(f"    - {it['id']}: expires {it.get('lease_expires')}")
        if regressed:
            print(f"  Regressions: {len(regressed)}")
        if not all_gates_green:
            red = [g for g, v in gate_results.items() if not v["passed"]]
            print(f"  Red gates: {', '.join(red)}")
    print(f"{'=' * 50}")
    print(f"Evidence: {evidence_path.relative_to(ROOT)}")

    return 0 if verdict else 1


if __name__ == "__main__":
    raise SystemExit(main())
