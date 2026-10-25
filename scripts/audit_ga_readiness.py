#!/usr/bin/env python3
"""
audit_ga_readiness.py — GA Readiness Ledger verifier.

Stdlib only (tomllib, subprocess, json, pathlib). No new dependencies.
Never mutates the ledger — only reports.

Usage:
  python3 scripts/audit_ga_readiness.py            # full audit
  python3 scripts/audit_ga_readiness.py --summary   # ledger table (fast CI)
  python3 scripts/audit_ga_readiness.py --gate G5   # single gate (scoped; never GA_READY)
  python3 scripts/audit_ga_readiness.py --no-emit   # do not write evidence JSON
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
# Verify commands must start with an allowed interpreter-neutral prefix so the
# resolver (venv-aware) is the single source of truth for the interpreter.
VALID_VERIFY_PREFIXES = ("python3 -m pytest", "python3 scripts/", "python3 -m bandit", "ruff ")
ALLOWED_VERIFY_NONPY = {"test ", "git remote "}


# ── Gate definitions ──────────────────────────────────────────────────────

GATE_PROBES: dict[str, list[dict]] = {
    "G1": [
        # G1 == "192 tests incl. destructive"; core suite ≈ 4m10s (HANDOVER §tests)
        {"name": "core-tests", "cmd": ["python3", "-m", "pytest", "tests/", "--ignore=tests/destructive", "-q", "--tb=line"], "cadence": "ci", "timeout": 600},
        {"name": "destructive-tests", "cmd": ["python3", "-m", "pytest", "tests/destructive/", "-q", "--tb=line"], "cadence": "ci", "timeout": 300},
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
    "G5": [
        {"name": "error-path-matrix", "cmd": "internal:g5_matrix_check", "cadence": "ci"},
    ],
    "G6": [
        {"name": "sbom-exists", "cmd": ["test", "-f", "sbom/cyclonedx.json"], "cadence": "release"},
    ],
    "G7": [
        {"name": "ruff", "cmd": ["python3", "-m", "ruff", "check", "src/", "tests/"], "cadence": "ci"},
        {"name": "ledger-invariants", "cmd": "internal:ledger_check", "cadence": "ci"},
        {"name": "dangling-references", "cmd": "internal:dangling_check", "cadence": "ci"},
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
        for verify_cmd in item.get("verify", []):
            if verify_cmd.startswith(tuple(ALLOWED_VERIFY_NONPY)):
                continue
            if not verify_cmd.startswith(VALID_VERIFY_PREFIXES):
                raise SystemExit(
                    f"FATAL: {item['id']} verify uses disallowed prefix (must start with "
                    f"{'/'.join(VALID_VERIFY_PREFIXES)}): {verify_cmd}"
                )

    return data


def _resolve_python() -> str:
    """Prefer the project venv interpreter so local runs match CI deps."""
    venv = ROOT / ".venv" / "bin" / "python"
    if venv.is_file():
        return str(venv)
    return "python3"


def run_cmd(cmd: list[str], timeout: int = 300) -> tuple[bool, str, int]:
    """Run a command, return (success, output, returncode)."""
    if cmd and cmd[0] == "python3":
        cmd = [_resolve_python()] + cmd[1:]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        r = subprocess.run(
            cmd, cwd=ROOT, env=env,
            capture_output=True, text=True, timeout=timeout,
        )
        output = (r.stdout or "") + (r.stderr or "")
        return r.returncode == 0, output.strip()[-800:], r.returncode
    except subprocess.TimeoutExpired:
        return False, "TIMEOUT", -1
    except FileNotFoundError:
        return False, f"command not found: {cmd[0]}", 127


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


def verify_closed_items(items: list[dict]) -> tuple[list[dict], list[dict]]:
    """Re-run verify commands for closed items.

    Returns (regressed, wiring_errors):
    - regressed: verify ran and failed (exit 1)
    - wiring_errors: verify had no tests collected (exit 5) — probe wiring bug, not product regression
    """
    regressed: list[dict] = []
    wiring_errors: list[dict] = []
    closed = [it for it in items if it["status"] == "closed"]
    for item in closed:
        for cmd_str in item.get("verify", []):
            cmd = cmd_str.split()
            ok, detail, rc = run_cmd(cmd, timeout=60)
            if not ok:
                if rc == 5:
                    wiring_errors.append({"item": item, "cmd": cmd_str, "detail": f"VERIFY_WIRING_ERROR (exit 5, no tests collected): {detail}"})
                else:
                    regressed.append({"item": item, "cmd": cmd_str, "detail": detail})
    return regressed, wiring_errors


def collect_test_ids(timeout: int = 120) -> tuple[list[str], str]:
    """Collect all pytest node IDs via the resolved interpreter. Returns (ids, raw_output)."""
    cmd = [_resolve_python(), "-m", "pytest", "--collect-only", "-q", "tests/"]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
    env.setdefault("QT_QPA_PLATFORM", "offscreen")
    try:
        r = subprocess.run(cmd, cwd=ROOT, env=env, capture_output=True, text=True, timeout=timeout)
        out = (r.stdout or "") + (r.stderr or "")
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return [], ""
    ids = []
    for line in out.splitlines():
        line = line.strip()
        if line and "::" in line and not line.startswith(("ERROR", "=====", "!", "ImportError")):
            ids.append(line.split()[0])
    return ids, out


def _verify_reference_resolves(target: str, test_ids: list[str]) -> bool:
    """Check a verify command or matrix citation references at least one collected test id.

    Accepts: raw node ID (`tests/foo.py::test_bar`), `pytest <file>::<nodeid> ...`, or `pytest <file>.py -k <kw>`.
    """
    target = target.strip()
    if "::" in target:
        # Check if target is directly a node ID (e.g. tests/foo.py::test_bar)
        if target in test_ids:
            return True
        # Otherwise extract node ID from command string (e.g. python3 -m pytest tests/foo.py::test_bar)
        toks = target.split()
        for tok in toks:
            if "::" in tok:
                return tok in test_ids
        return False
    if "-k" in target:
        parts = target.split()
        try:
            kw = parts[parts.index("-k") + 1]
        except IndexError:
            return False
        # node IDs keep the `.py` before `::` (e.g. tests/foo.py::test_x)
        base = [t for t in target.split() if t.endswith(".py")]
        file_prefix = base[0] + "::" if base else ""
        return any(file_prefix in t and kw in t for t in test_ids)
    return True


def run_dangling_check(items: list[dict]) -> tuple[bool, str]:
    """Validate that every verify: reference and G5 matrix citation resolves.

    This catches aspirational verify commands (closed items whose verify
    matches no real test) and keeps closed items honest.
    """
    test_ids, _raw = collect_test_ids()
    problems: list[str] = []

    for item in items:
        if item["status"] != "closed":
            continue
        for cmd_str in item.get("verify", []):
            if cmd_str.startswith("test -f "):
                file_arg = cmd_str.split("test -f ", 1)[1].strip()
                if not (ROOT / file_arg).is_file():
                    problems.append(f"{item['id']}: verify file missing: {cmd_str}")
            elif cmd_str.startswith("test "):
                # shell-style `test <expr>` — resolve operands that look like paths
                toks = cmd_str.split()[1:]
                for tok in toks:
                    p = ROOT / tok
                    if p.is_file() or p.is_dir():
                        break
                else:
                    problems.append(f"{item['id']}: verify test references no existing path: {cmd_str}")
            elif "pytest" in cmd_str:
                if not _verify_reference_resolves(cmd_str, test_ids):
                    problems.append(f"{item['id']}: verify references no collected test: {cmd_str}")

    if problems:
        return False, "; ".join(problems[:10])
    return True, f"all closed verify references resolve ({len(test_ids)} collected)"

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


def run_claim_lint(items: list[dict]) -> tuple[bool, str]:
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
                if phrase.lower() in stripped and not _is_negated(line, phrase):
                    violations.append(f"{fname}:{lineno}: banned phrase '{phrase}'")

    if violations:
        return False, "; ".join(violations[:10])

    # G8 active-leases-visible check: every accepted-lease ledger item must appear by ID in KNOWN_LIMITATIONS.md
    accepted_items = [it["id"] for it in items if it.get("disposition") == "accepted-lease" and it.get("status") in ("open", "resolved-pending-verify")]
    know_lim = ROOT / "docs" / "release" / "KNOWN_LIMITATIONS.md"
    if know_lim.is_file():
        text = know_lim.read_text(encoding="utf-8")
        missing_leases = [item_id for item_id in accepted_items if item_id not in text]
        if missing_leases:
            return False, f"accepted-lease item(s) missing from KNOWN_LIMITATIONS.md: {', '.join(missing_leases)}"

    return True, "clean"


def run_g5_matrix_check(items: list[dict]) -> tuple[bool, str]:
    """Parse G5 error-path matrix from GA_READINESS_AUDIT.md and verify all citations.

    Validates:
    - Matrix section §5 exists and has at least 1 row
    - Every row has a valid Status ('verified' or 'known-limitation')
    - Every 'known-limitation' row references an open ledger item (e.g. GA-008)
    - Every row citation resolves to a collected pytest test node ID
    """
    audit_doc = ROOT / "docs" / "validation" / "GA_READINESS_AUDIT.md"
    if not audit_doc.is_file():
        return False, "GA_READINESS_AUDIT.md missing"

    lines = audit_doc.read_text(encoding="utf-8").splitlines()
    matrix_rows: list[dict[str, str]] = []
    in_section = False
    header_seen = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("## 5. Error-path audit matrix"):
            in_section = True
            continue
        if in_section and stripped.startswith("## "):
            break
        if in_section and stripped.startswith("| Failure mode |"):
            header_seen = True
            continue
        if in_section and header_seen and stripped.startswith("|") and not stripped.startswith("|---"):
            cols = [c.strip() for c in stripped.split("|")[1:-1]]
            if len(cols) >= 5:
                matrix_rows.append({
                    "mode": cols[0],
                    "surface": cols[1],
                    "policy": cols[2],
                    "status": cols[3],
                    "citation": cols[4].strip("`"),
                    "asserts": cols[5] if len(cols) > 5 else "",
                    "mutation_verified": (cols[6].strip("`").strip()) if len(cols) > 6 else "",
                })

    EXPECTED_G5_ROW_COUNT = 11
    if len(matrix_rows) != EXPECTED_G5_ROW_COUNT:
        return False, f"G5 matrix row count mismatch: found {len(matrix_rows)}, expected {EXPECTED_G5_ROW_COUNT}"

    test_ids, _raw = collect_test_ids()
    open_item_ids = {it["id"] for it in items if it["status"] in ("open", "resolved-pending-verify")}

    problems: list[str] = []
    verified_count = 0
    limitation_count = 0

    for row in matrix_rows:
        st = row["status"]
        cit = row["citation"]
        mode = row["mode"]
        mut_ver = row.get("mutation_verified", "")

        if st not in ("verified", "known-limitation"):
            problems.append(f"row '{mode}': unknown status '{st}'")
            continue

        if st == "verified":
            ev_dir = ROOT / "reports" / "audits" / "mutation_evidence"
            if mut_ver == "audit-only":
                pass  # pre-existing protocol rows designate audit-only, no automated evidence required
            elif not mut_ver or mut_ver in ("pending", ""):
                problems.append(
                    f"row '{mode}': verified status requires a mutation evidence file reference "
                    f"under reports/audits/mutation_evidence/ (found '{mut_ver or 'empty'}' — pending/empty fails)"
                )
            else:
                ev_path = (ev_dir / mut_ver) if ev_dir.is_dir() else Path()
                if not ev_path.is_file():
                    problems.append(
                        f"row '{mode}': mutation evidence file not found: reports/audits/mutation_evidence/{mut_ver}"
                    )
                else:
                    # Semantic cross-check: the evidence file must testify the SAME test the row cites
                    try:
                        ev_data = json.loads(ev_path.read_text(encoding="utf-8"))
                    except Exception:
                        ev_data = {}
                    ev_test = (ev_data.get("test_node") or "").strip()
                    # Normalize both to a stable node id (strip any trailing params / whitespace)
                    ev_norm = ev_test.replace(" ", "")
                    cit_norm = cit.replace(" ", "")
                    if ev_test and ev_norm != cit_norm:
                        problems.append(
                            f"row '{mode}': mutation evidence {mut_ver} testifies test_node "
                            f"'{ev_test}' but row cites '{cit}' (cross-wired evidence)"
                        )

        if st == "known-limitation":
            limitation_count += 1
            # Must reference an open ledger item in surface or asserts (e.g. GA-008)
            found_ref = any(open_id in row["surface"] or open_id in row["asserts"] for open_id in open_item_ids)
            if not found_ref:
                problems.append(f"row '{mode}' known-limitation must cite open ledger item (e.g. GA-008)")
        else:
            verified_count += 1

        if not _verify_reference_resolves(cit, test_ids):
            problems.append(f"row '{mode}' citation dangling: {cit}")

    if problems:
        return False, "; ".join(problems[:10])

    detail = f"G5 matrix: {len(matrix_rows)} rows ({verified_count} verified, {limitation_count} known-limitation)"
    return True, detail


# ── Gate evaluation ───────────────────────────────────────────────────────

def evaluate_gate(gate_id: str, cadence: str | None, items: list[dict]) -> tuple[bool, list[dict]]:
    """Evaluate a single gate. Returns (passed, results_list)."""
    results = []
    probes = GATE_PROBES.get(gate_id, [])

    # Empty gate = NOT_ASSESSED (blocking, not PASS) — PR-1a harness fix
    if not probes:
        results.append({"name": "no-probes", "status": "NOT_ASSESSED", "detail": "gate has no probes — populate error-path matrix"})
        return False, results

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
            ok, detail = run_claim_lint(items)
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})
        elif cmd == "internal:dangling_check":
            ok, detail = run_dangling_check(items)
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})
        elif cmd == "internal:g5_matrix_check":
            ok, detail = run_g5_matrix_check(items)
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})
        else:
            to = probe.get("timeout", 300)
            ok, detail, _rc = run_cmd(cmd, timeout=to)
            results.append({"name": probe["name"], "status": "PASS" if ok else "FAIL", "detail": detail})

    all_pass = all(r["status"] not in ("FAIL", "NOT_ASSESSED") for r in results)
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


def _git_head() -> str:
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT,
            capture_output=True, text=True, timeout=15,
        )
        return r.stdout.strip() if r.returncode == 0 else "unknown"
    except Exception:
        return "unknown"


def _working_tree_clean() -> bool:
    """Return True only when git reports no tracked or untracked changes.

    Generated benchmark results are tracked evidence, not an exception: if a
    test rewrites them, the tree is dirty and release evidence must say so.
    """
    try:
        r = subprocess.run(
            ["git", "status", "--porcelain", "--untracked-files=all"], cwd=ROOT,
            capture_output=True, text=True, timeout=15,
        )
        if r.returncode != 0:
            return False
        return not r.stdout.strip()
    except Exception:
        return False


def emit_evidence(
    gate_results: dict,
    items: list[dict],
    regressed: list[dict],
    wiring_errors: list[dict],
    verdict: bool,
    scope: str,
    target_release: str,
) -> Path:
    """Write immutable evidence JSON for a full or explicitly scoped run."""
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = EVIDENCE_DIR / f"ga_readiness_{ts}.json"

    open_mfg = check_open_must_fix(items)
    expired = check_expired_leases(items)

    evidence = {
        "timestamp": datetime.now().isoformat(),
        "ledger_path": str(LEDGER_PATH.relative_to(ROOT)),
        "target_release": target_release,
        "interpreter": _resolve_python(),
        "git_head": _git_head(),
        "working_tree_clean": _working_tree_clean(),
        "scope": scope,
        "verdict": "GA_READY" if verdict else "NOT_READY",
        "ga_ready": bool(verdict),
        "gates": gate_results,
        "open_must_fix_ga": [i["id"] for i in open_mfg],
        "expired_leases": [i["id"] for i in expired],
        "regressed_items": [{"id": r["item"]["id"], "cmd": r["cmd"]} for r in regressed],
        "verify_wiring_errors": [{"id": w["item"]["id"], "cmd": w["cmd"]} for w in wiring_errors],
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
    parser.add_argument("--no-emit", action="store_true", help="Do not write an evidence JSON")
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
    wiring_errors: list[dict] = []
    if not args.no_verify_closed:
        print("\n── Re-verifying closed items ──")
        regressed, wiring_errors = verify_closed_items(items)
        for r in regressed:
            print(f"  ❌ REGRESSED {r['item']['id']}: {r['cmd']}")
            print(f"     {r['detail'][:200]}")
        for w in wiring_errors:
            print(f"  ❌ VERIFY_WIRING_ERROR {w['item']['id']}: {w['cmd']}")
            print(f"     {w['detail'][:200]}")
        if not regressed and not wiring_errors:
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
    no_regressions = len(regressed) == 0 and len(wiring_errors) == 0
    full_scope = args.gate is None and args.cadence is None
    tree_clean = _working_tree_clean()
    scoped_ok = all_gates_green and no_regressions and not open_mfg and not expired
    verdict = full_scope and scoped_ok and tree_clean
    scope = "full" if full_scope else (
        f"gate:{args.gate}" if args.gate else f"cadence:{args.cadence}"
    )

    # 5. Emit evidence. Partial runs are explicitly NOT_READY: a single green
    # gate is not evidence that the release is GA-ready.
    evidence_path = None
    if not args.no_emit:
        evidence_path = emit_evidence(
            gate_results, items, regressed, wiring_errors, verdict, scope,
            meta["target_release"],
        )

    # 6. Print verdict
    print(f"\n{'=' * 50}")
    if full_scope:
        print("  GA_READY=true" if verdict else "  GA_READY=false")
    else:
        print(f"  SCOPED_RUN={scope}")
        print("  SCOPE_GREEN=true" if scoped_ok else "  SCOPE_GREEN=false")
    if full_scope and not tree_clean:
        print("  Working tree is dirty; evidence is not citable for a release.")
    if not scoped_ok:
        if not all_gates_green:
            red = [g for g, v in gate_results.items() if not v["passed"]]
            print(f"  Red gates: {', '.join(red)}")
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
        if wiring_errors:
            print(f"  Verify wiring errors: {len(wiring_errors)}")
        if not all_gates_green:
            red = [g for g, v in gate_results.items() if not v["passed"]]
            print(f"  Red gates: {', '.join(red)}")
    print(f"{'=' * 50}")
    if evidence_path is not None:
        print(f"Evidence: {evidence_path.relative_to(ROOT)}")

    return 0 if scoped_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
