"""
Lazy validator registry.

Does not import concrete validators at module top-level (avoids cycle with validators.py).
Plugin loading does not mutate ``sys.path``.
"""

from __future__ import annotations

import importlib
from pathlib import Path
from typing import TYPE_CHECKING

from src.utils.logger import logger
from src.utils.validator_base import FileValidator

if TYPE_CHECKING:
    pass

_REGISTRY: ValidatorRegistry | None = None


class ValidatorRegistry:
    """
    Registry for dynamic loading of file validators.
    Follows the Phase 2 Plugin Architecture roadmap.
    """

    def __init__(self, plugin_dir: str = "src/validators"):
        self.plugin_dir = Path(plugin_dir)
        self.validators: dict[str, FileValidator] = {}
        self._load_internal_validators()
        self._load_plugins()

    def _load_internal_validators(self) -> None:
        """Loads default validators from src.utils.validators (lazy import)."""
        from src.utils.validators import (
            DOCXValidator,
            JPEGValidator,
            MP4Validator,
            PNGValidator,
            TextValidator,
            ZIPValidator,
        )

        self.validators["jpeg"] = JPEGValidator()
        self.validators["png"] = PNGValidator()
        self.validators["text"] = TextValidator()
        self.validators["zip"] = ZIPValidator()
        self.validators["docx"] = DOCXValidator()
        self.validators["mp4"] = MP4Validator()

    def _load_plugins(self) -> None:
        """Loads external validators from the plugin package (package import only)."""
        if not self.plugin_dir.exists():
            return

        for file in self.plugin_dir.glob("*.py"):
            if file.name == "__init__.py":
                continue

            module_name = f"src.validators.{file.stem}"
            try:
                module = importlib.import_module(module_name)
                if hasattr(module, "register"):
                    name, validator = module.register()
                    if isinstance(validator, FileValidator):
                        self.validators[name.lower()] = validator
                        logger.info(f"Loaded validator plugin: {name}")
            except Exception as e:
                logger.error(f"Failed to load validator plugin {file.name}: {e}")

    def get(self, file_type: str) -> FileValidator:
        return self.validators.get(file_type.lower(), FileValidator())


def get_registry() -> ValidatorRegistry:
    """Process-wide lazy singleton."""
    global _REGISTRY
    if _REGISTRY is None:
        _REGISTRY = ValidatorRegistry()
    return _REGISTRY


def reset_registry_for_tests() -> None:
    """Drop singleton (unit tests only)."""
    global _REGISTRY
    _REGISTRY = None


def get_validator(file_type: str) -> FileValidator:
    return get_registry().get(file_type)


# Backward-compatible name used by older call sites that did ``from ... import registry``
# Access via property-like module attribute: prefer get_registry().
class _RegistryProxy:
    def __getattr__(self, name: str):
        return getattr(get_registry(), name)


registry = _RegistryProxy()
