"""Phase 1 architecture hygiene: layer edges and import safety (no product behavior)."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"


def _imports_from(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                found.add(node.module)
    return found


def test_repair_does_not_import_services_bridge():
    path = SRC / "repair" / "resurrection_bridge.py"
    imports = _imports_from(path)
    assert "src.services.bridge" not in imports
    assert "src.services" not in imports
    # Canonical backends live under repair
    assert "src.repair.backends" in imports


def test_repair_backends_do_not_import_services():
    path = SRC / "repair" / "backends.py"
    for name in _imports_from(path):
        assert not name.startswith("src.services"), name


def test_validator_base_has_no_registry_import():
    path = SRC / "utils" / "validator_base.py"
    imports = _imports_from(path)
    assert "src.utils.validator_registry" not in imports
    assert "src.utils.validators" not in imports


def test_get_validator_roundtrip():
    from src.utils.validator_registry import reset_registry_for_tests
    from src.utils.validators import get_validator

    reset_registry_for_tests()
    v = get_validator("jpeg")
    assert v is not None
    assert hasattr(v, "validate")
    # Second call reuses singleton path
    v2 = get_validator("png")
    assert v2 is not None


def test_services_bridge_reexports_backends():
    from src.repair.backends import LocalBackend as L1
    from src.repair.backends import ModelBackend as M1
    from src.repair.backends import RepairBridge as R1
    from src.services.bridge import LocalBackend as L2
    from src.services.bridge import ModelBackend as M2
    from src.services.bridge import RepairBridge as R2

    assert M1 is M2
    assert L1 is L2
    assert R1 is R2


def test_manager_import_smoke():
    from src.services.manager import UndeletionManager
    from src.utils.validators import get_validator

    assert UndeletionManager is not None
    assert get_validator("text") is not None
