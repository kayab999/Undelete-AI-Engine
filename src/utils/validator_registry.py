import importlib
import sys
from pathlib import Path
from src.utils.logger import logger
from src.utils.validators import FileValidator

class ValidatorRegistry:
    """
    Registry for dynamic loading of file validators.
    Follows the Phase 2 Plugin Architecture roadmap.
    """
    def __init__(self, plugin_dir: str = "src/validators"):
        self.plugin_dir = Path(plugin_dir)
        self.validators = {}
        self._load_internal_validators()
        self._load_plugins()

    def _load_internal_validators(self):
        """Loads default validators from src.utils.validators."""
        from src.utils.validators import (
            JPEGValidator, PNGValidator, TextValidator, 
            ZIPValidator, DOCXValidator, MP4Validator
        )
        self.validators["jpeg"] = JPEGValidator()
        self.validators["png"] = PNGValidator()
        self.validators["text"] = TextValidator()
        self.validators["zip"] = ZIPValidator()
        self.validators["docx"] = DOCXValidator()
        self.validators["mp4"] = MP4Validator()

    def _load_plugins(self):
        """Loads external validators from the plugin directory."""
        if not self.plugin_dir.exists():
            self.plugin_dir.mkdir(parents=True, exist_ok=True)
            return

        sys.path.append(str(self.plugin_dir.parent.parent)) # Ensure we can import from src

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

# Global registry instance
registry = ValidatorRegistry()
