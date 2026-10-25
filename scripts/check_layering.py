#!/usr/bin/env python3
"""
check_layering.py — AST import-graph probe for dependency direction rules.

Enforces the layer diagram from DEVELOPMENT_GUIDE.md:

    entrypoints → services.manager → phase services → utils | models | repair

Forbidden edges:
    repair  ↛ services
    utils   ↛ services | gui | entrypoints
    models  ↛ services | gui
    config  ↛ services

Usage:
    python3 scripts/check_layering.py
    python3 scripts/check_layering.py --forbid-session-bag
"""

from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"

# ── Forbidden import rules ────────────────────────────────────────────────

FORBIDDEN_RULES: list[tuple[str, list[str], str]] = [
    # (source_package, forbidden_target_prefixes, reason)
    ("src.repair", ["src.services"], "repair ↛ services (layer violation A1-4)"),
    ("src.utils", ["src.services", "src.gui", "src.cli", "src.mcp_server"], "utils ↛ services|gui|entrypoints"),
    ("src.models", ["src.services", "src.gui"], "models ↛ services|gui"),
    ("src.config", ["src.services"], "config ↛ services"),
]


def _get_imports(path: Path) -> set[str]:
    """Extract all import module names from a Python file."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return set()
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                found.add(node.module)
    return found


def _module_name(path: Path) -> str:
    """Convert file path to dotted module name relative to ROOT."""
    rel = path.relative_to(ROOT)
    parts = list(rel.with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def check_forbidden_edges() -> list[str]:
    """Check all Python files for forbidden import edges."""
    violations = []
    for py_file in SRC.rglob("*.py"):
        if "__pycache__" in str(py_file):
            continue
        mod_name = _module_name(py_file)
        imports = _get_imports(py_file)

        for source_pkg, forbidden_targets, reason in FORBIDDEN_RULES:
            if not mod_name.startswith(source_pkg):
                continue
            for imp in imports:
                # Skip TYPE_CHECKING imports (we'd need more sophisticated
                # analysis; the architecture tests cover this already)
                for target in forbidden_targets:
                    if imp.startswith(target):
                        violations.append(
                            f"{mod_name} → {imp}  [{reason}]"
                        )
    return violations


def check_session_bag() -> list[str]:
    """Check for session-bag pattern: services accessing self.m private attrs."""
    violations = []
    services_dir = SRC / "services"
    if not services_dir.is_dir():
        return violations

    for py_file in services_dir.glob("*_service.py"):
        content = py_file.read_text(encoding="utf-8")
        try:
            tree = ast.parse(content, filename=str(py_file))
        except SyntaxError:
            continue

        for node in ast.walk(tree):
            # Look for self.m....<private> access, including cross-service chains
            # such as self.m.reassembly._private().
            if not isinstance(node, ast.Attribute) or not node.attr.startswith("_"):
                continue
            chain: list[str] = [node.attr]
            cursor = node.value
            while isinstance(cursor, ast.Attribute):
                chain.append(cursor.attr)
                cursor = cursor.value
            if not (
                isinstance(cursor, ast.Name)
                and cursor.id == "self"
                and len(chain) >= 3
                and chain[-1] == "m"
            ):
                continue
            rendered = "self.m." + ".".join(reversed(chain[:-1]))
            violations.append(
                f"{py_file.name}:{node.lineno} — {rendered} "
                f"(session bag: private access through manager)"
            )
    return violations


def main() -> int:
    parser = argparse.ArgumentParser(description="Layer dependency probe")
    parser.add_argument("--forbid-session-bag", action="store_true",
                        help="Also flag session-bag self.m._private access")
    args = parser.parse_args()

    print("Layer Dependency Probe")
    print("=" * 50)

    # Forbidden edges
    edge_violations = check_forbidden_edges()
    if edge_violations:
        print(f"\n❌ {len(edge_violations)} forbidden import edge(s):")
        for v in edge_violations:
            print(f"  {v}")
    else:
        print("\n✓ No forbidden import edges")

    # Session bag
    bag_violations: list[str] = []
    if args.forbid_session_bag:
        bag_violations = check_session_bag()
        if bag_violations:
            print(f"\n❌ {len(bag_violations)} session-bag access(es):")
            for v in bag_violations:
                print(f"  {v}")
        else:
            print("\n✓ No session-bag private access")

    total = len(edge_violations) + len(bag_violations)
    if total:
        print(f"\n{total} violation(s) found.")
        return 1
    print("\nAll layer checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
