"""
UndeletionManager — facade / orchestrator.

Phase logic lives in dedicated services (behavior-preserving architecture split):
  - ScanService
  - ReassemblyService
  - ResurrectionService
  - AuditService

Public API is unchanged for CLI, GUI, and MCP.
RecoverySession holds per-run state (A1-1 remediation); Manager delegates to it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Optional

from src.config import (
    CLASSIFIER_PATH,
    SEQUENCER_PATH,
    REPAIRER_PATH,
    HEALTHY_THRESHOLD,
    CORRUPT_THRESHOLD,  # noqa: F401 — re-exported for historical tests
    # Re-exported so tests can monkeypatch caps on this module (historical import path)
    MAX_FRAGMENT_COUNT as MAX_FRAGMENT_COUNT,  # noqa: F401
    MAX_FRAGMENT_STORE_MB as MAX_FRAGMENT_STORE_MB,  # noqa: F401
    MAX_RECOVERY_SIZE_MB as MAX_RECOVERY_SIZE_MB,  # noqa: F401
    MIN_FREE_DISK_MB as MIN_FREE_DISK_MB,  # noqa: F401
)
from src.utils.validators import get_validator as get_validator  # noqa: F401
from src.services.session import RecoverySession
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
from src.services.phase_common import CLASS_MAP  # noqa: F401 — used via RecoverySession default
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
    Holds a RecoverySession for per-run state (A1-1).
    """

    def __init__(self, classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH):
        # Session owns per-run state (active_groups, output_dir, reporters, models)
        self.session = RecoverySession(
            classifier_path=Path(classifier_path),
            sequencer_path=Path(sequencer_path),
        )
        # Keep direct refs for backward compat (tests access manager.clusterer etc.)
        # They point to the same objects as session.* so they stay in sync.
        self.classifier_path = self.session.classifier_path
        self.sequencer_path = self.session.sequencer_path
        self.degraded_mode = self.session.degraded_mode
        self.clusterer = self.session.clusterer
        self.reassembler = self.session.reassembler
        self.triage_router = self.session.triage_router
        self.diagnostics = self.session.diagnostics

        # Phase services (share this manager; services may access session via self.m.session)
        self.scan = ScanService(self)
        self.reassembly = ReassemblyService(self)
        self.resurrection = ResurrectionService(self)
        self.audit = AuditService(self)

    # --- Session-backed properties (so manager.active_groups etc. proxy to session) ---
    @property
    def active_groups(self):
        return self.session.active_groups

    @active_groups.setter
    def active_groups(self, value):
        self.session.active_groups = value

    @property
    def output_dir(self):
        return self.session.output_dir

    @output_dir.setter
    def output_dir(self, value):
        self.session.output_dir = value

    @property
    def reporter(self):
        return self.session.reporter

    @reporter.setter
    def reporter(self, value):
        self.session.reporter = value

    @property
    def forensic_reporter(self):
        return self.session.forensic_reporter

    @forensic_reporter.setter
    def forensic_reporter(self, value):
        self.session.forensic_reporter = value

    @property
    def class_map(self):
        return self.session.class_map

    @class_map.setter
    def class_map(self, value):
        self.session.class_map = value

    @property
    def repair_bridge(self):
        return self.session.repair_bridge

    @repair_bridge.setter
    def repair_bridge(self, value):
        self.session.repair_bridge = value

    @property
    def resurrection_bridge(self):
        return self.session.resurrection_bridge

    @resurrection_bridge.setter
    def resurrection_bridge(self, value):
        self.session.resurrection_bridge = value

    @property
    def _last_recover_response(self):
        return self.session._last_recover_response

    @_last_recover_response.setter
    def _last_recover_response(self, value):
        self.session._last_recover_response = value

    @property
    def _gui_cancel_token(self):
        return getattr(self.session, "_gui_cancel_token", None)

    @_gui_cancel_token.setter
    def _gui_cancel_token(self, value):
        self.session._gui_cancel_token = value

    def __getattr__(self, name):
        # Delegate unknown attrs to session (for future session fields)
        session = object.__getattribute__(self, "session") if "session" in self.__dict__ else None
        if session is not None and hasattr(session, name):
            return getattr(session, name)
        raise AttributeError(f"{type(self).__name__!r} object has no attribute {name!r}")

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
        reporter: Optional[object] = None,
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
        reporter: Optional[object] = None,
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
