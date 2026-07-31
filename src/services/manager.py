"""
UndeletionManager — facade / orchestrator.

Phase logic lives in dedicated services (behavior-preserving architecture split):
  - ScanService
  - ReassemblyService
  - ResurrectionService
  - AuditService

Public API is unchanged for CLI, GUI, and MCP.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from src.config import (
    CLASSIFIER_PATH,
    SEQUENCER_PATH,
    REPAIRER_PATH,
    HEALTHY_THRESHOLD,
    CORRUPT_THRESHOLD,
    # Re-exported so tests can monkeypatch caps on this module (historical import path)
    MAX_FRAGMENT_COUNT as MAX_FRAGMENT_COUNT,  # noqa: F401
    MAX_FRAGMENT_STORE_MB as MAX_FRAGMENT_STORE_MB,  # noqa: F401
    MAX_RECOVERY_SIZE_MB as MAX_RECOVERY_SIZE_MB,  # noqa: F401
    MIN_FREE_DISK_MB as MIN_FREE_DISK_MB,  # noqa: F401
)
from src.utils.validators import get_validator as get_validator  # noqa: F401
from src.utils.clusterer import FragmentClusterer
from src.utils.reassembler import Reassembler
from src.utils.reporter import ScanReporter
from src.services.triage_router import TriageRouter
from src.services.diagnostics import DiagnosticEngine
from src.models.ipc_contracts import (
    RecoverResponse,
    CorruptionManifest,
    ResurrectBatchRequest,
    ResurrectBatchResponse,
    RepairResponse,
    FileListingResponse,
    RecoveryReport,
)
from src.utils.logger import logger
from src.utils.security import (
    validate_output_path,
    validate_read_path,
    validate_checkpoint_path,
)
from src.utils.output_lock import holding_output_lock
from src.services.phase_common import CLASS_MAP
from src.services.scan_service import ScanService
from src.services.reassembly_service import ReassemblyService
from src.services.resurrection_service import ResurrectionService
from src.services.audit_service import AuditService

# Re-export for callers that imported from manager historically
from src.services.phase_common import MANIFEST_FILENAME, RECOVER_RESPONSE_FILENAME  # noqa: F401


class UndeletionManager:
    """
    Central orchestrator for the undeletion process.
    Decouples core logic from CLI/UI/MCP; delegates to phase services.
    """

    def __init__(self, classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH):
        self.classifier_path = Path(classifier_path)
        self.sequencer_path = Path(sequencer_path)

        self.degraded_mode = False
        if not self.classifier_path.exists() or not self.sequencer_path.exists():
            logger.warning(
                f"AI models not found at {self.classifier_path} or {self.sequencer_path}. "
                "Entering degraded mode (Magic Byte only)."
            )
            self.degraded_mode = True

        self.clusterer = FragmentClusterer()

        if not self.degraded_mode:
            self.reassembler = Reassembler(str(self.classifier_path), str(self.sequencer_path))
        else:
            self.reassembler = None

        self.repair_bridge = None
        self.resurrection_bridge = None
        self.triage_router = TriageRouter(HEALTHY_THRESHOLD, CORRUPT_THRESHOLD)
        self.diagnostics = DiagnosticEngine()
        self._last_recover_response: RecoverResponse | None = None

        self.class_map = dict(CLASS_MAP)
        self.active_groups = {name: [] for name in self.class_map.values()}
        self.reporter = None
        self.forensic_reporter = None
        self.output_dir = None

        # Phase services (share this session object)
        self.scan = ScanService(self)
        self.reassembly = ReassemblyService(self)
        self.resurrection = ResurrectionService(self)
        self.audit = AuditService(self)

    # ------------------------------------------------------------------
    # Public API — thin facade (stable for CLI / GUI / MCP)
    # ------------------------------------------------------------------

    def enable_ai_repair(self, model_path=REPAIRER_PATH):
        return self.resurrection.enable_ai_repair(model_path)

    def build_corruption_manifest(self, output_dir: str, include_unrecoverable: bool = False) -> CorruptionManifest:
        return self.audit.build_corruption_manifest(output_dir, include_unrecoverable=include_unrecoverable)

    def get_corruption_manifest(self, output_dir: str) -> CorruptionManifest:
        return self.audit.get_corruption_manifest(output_dir)

    def list_recovered_files(self, output_dir: str) -> FileListingResponse:
        return self.audit.list_recovered_files(output_dir)

    def get_recovery_report(self, output_dir: str) -> RecoveryReport:
        return self.audit.get_recovery_report(output_dir)

    def resurrect_file(
        self,
        file_path: str,
        file_type: str,
        output_dir: str,
        rules_only: bool = False,
        integrity_threshold: float = HEALTHY_THRESHOLD,
    ) -> RepairResponse:
        return self.resurrection.resurrect_file(
            file_path,
            file_type,
            output_dir,
            rules_only=rules_only,
            integrity_threshold=integrity_threshold,
        )

    def resurrect_batch(self, request: ResurrectBatchRequest) -> ResurrectBatchResponse:
        return self.resurrection.resurrect_batch(request)

    def escalate_repair(
        self,
        file_path: str,
        file_type: str,
        api_key: str,
        model_name: str = "openai/gpt-3.5-turbo",
    ) -> RepairResponse:
        return self.resurrection.escalate_repair(file_path, file_type, api_key, model_name=model_name)

    def repair_header_for_file(self, file_path: str, file_type: str, output_dir: str | None = None) -> str:
        return self.resurrection.repair_header_for_file(file_path, file_type, output_dir=output_dir)

    def run_metadata_scan(self, image_path: str):
        return self.scan.run_metadata_scan(image_path)

    def get_image_metadata(self, image_path: str):
        return self.scan.get_image_metadata(image_path)

    def run_scan_only(self, image_path: str, columns: int = 64, output_dir: Optional[str] = None) -> str:
        return self.scan.run_scan_only(image_path, columns=columns, output_dir=output_dir)

    def run_scan(
        self,
        image_path: str,
        on_progress: Optional[Callable[[int], None]] = None,
        on_fragment: Optional[Callable[[int, int, bytes], None]] = None,
        reporter: Optional[ScanReporter] = None,
        checkpoint_path: Optional[str] = None,
        output_dir: Optional[str] = None,
        *,
        _lock_held: bool = False,
    ):
        return self.scan.run_scan(
            image_path,
            on_progress=on_progress,
            on_fragment=on_fragment,
            reporter=reporter,
            checkpoint_path=checkpoint_path,
            output_dir=output_dir,
            _lock_held=_lock_held,
        )

    def run_reassembly(
        self,
        output_dir: str,
        use_genetic: bool = False,
        *,
        _lock_held: bool = False,
    ) -> RecoverResponse:
        return self.reassembly.run_reassembly(output_dir, use_genetic=use_genetic, _lock_held=_lock_held)

    def get_map_string(self) -> str:
        return self.scan.get_map_string()

    def run_full_recovery(
        self,
        image_path: str,
        output_dir: str,
        on_progress: Optional[Callable[[int], None]] = None,
        on_fragment: Optional[Callable[[int, int, bytes], None]] = None,
        reporter: Optional[ScanReporter] = None,
        use_genetic: bool = False,
        checkpoint_path: Optional[str] = None,
        skip_scan: bool = False,
    ):
        try:
            output_path = Path(validate_output_path(output_dir))
            validate_read_path(str(image_path))
            if checkpoint_path:
                checkpoint_path = validate_checkpoint_path(checkpoint_path)
        except ValueError as e:
            logger.error(str(e))
            raise

        import os

        os.makedirs(output_path, exist_ok=True)
        prior_scan_dir = self.output_dir
        self.output_dir = str(output_path)

        with holding_output_lock(self.output_dir, "full_recovery"):
            from src.utils.cleanup import cleanup_scratch_directory

            cleanup_scratch_directory(self.output_dir, max_age_seconds=86400)

            from src.utils.disk_ops import DiskImageReader
            from src.utils.reporter import ForensicReporter

            with DiskImageReader(image_path) as reader:
                source_hash = reader.calculate_hash()
            self.forensic_reporter = ForensicReporter(image_path, source_hash, output_path)

            if skip_scan:
                if not any(self.active_groups.values()):
                    raise RuntimeError("skip_scan requested but no scan results are available. Run a scan first.")
                if prior_scan_dir != str(output_path):
                    logger.warning(
                        "skip_scan ignored: fragment directory %s does not match output %s",
                        prior_scan_dir,
                        output_path,
                    )
                    self.run_scan(
                        image_path,
                        on_progress,
                        on_fragment,
                        reporter,
                        checkpoint_path,
                        output_dir=self.output_dir,
                        _lock_held=True,
                    )
                else:
                    logger.info("Skipping scan phase; reusing cached fragment data.")
            else:
                self.run_scan(
                    image_path,
                    on_progress,
                    on_fragment,
                    reporter,
                    checkpoint_path,
                    output_dir=self.output_dir,
                    _lock_held=True,
                )
            return self.run_reassembly(self.output_dir, use_genetic, _lock_held=True)

    # ------------------------------------------------------------------
    # Compatibility shims — private helpers used by tests / older callers
    # ------------------------------------------------------------------

    def _save_state(self, checkpoint_path: str, last_block: int, active_groups: dict, reporter=None):
        return self.scan._save_state(checkpoint_path, last_block, active_groups, reporter)

    def _save_recover_response(self, output_dir: str, response: RecoverResponse) -> None:
        return self.reassembly._save_recover_response(output_dir, response)

    def _get_recover_response(self, output_dir: str) -> RecoverResponse | None:
        return self.reassembly._get_recover_response(output_dir)

    def _load_recover_response(self, output_dir: str) -> RecoverResponse | None:
        return self.reassembly._load_recover_response(output_dir)

    def _manifest_path(self, output_dir: str) -> Path:
        return self.audit._manifest_path(output_dir)
