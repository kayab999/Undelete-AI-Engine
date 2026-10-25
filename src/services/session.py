"""
RecoverySession — context object for a recovery run.

Holds per-run state that was previously on UndeletionManager's session bag
(active_groups, output_dir, reporters, models, routers). Services take Session
instead of the full facade, reducing coupling (A1-1) and enabling unit tests
without Manager.

This is behavior-preserving: Manager remains the public facade and delegates
to Session for state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from src.config import (
    CLASSIFIER_PATH,
    SEQUENCER_PATH,
    HEALTHY_THRESHOLD,
    CORRUPT_THRESHOLD,
    gpu_enabled,
)
from src.services.phase_common import CLASS_MAP
from src.services.triage_router import TriageRouter
from src.services.diagnostics import DiagnosticEngine
from src.utils.clusterer import FragmentClusterer
from src.utils.reassembler import Reassembler
from src.utils.logger import logger


@dataclass
class RecoverySession:
    """Per-recovery context. Owns fragment groups, paths, and reporters."""

    # Paths / models
    classifier_path: Path = field(default_factory=lambda: Path(CLASSIFIER_PATH))
    sequencer_path: Path = field(default_factory=lambda: Path(SEQUENCER_PATH))
    output_dir: Optional[str] = None

    # Classification / reassembly state
    class_map: dict = field(default_factory=lambda: dict(CLASS_MAP))
    active_groups: dict = field(default_factory=dict)
    reporter: Optional[object] = None
    forensic_reporter: Optional[object] = None

    # Models / routers (initialized in __post_init__)
    clusterer: FragmentClusterer = field(default=None)  # type: ignore[assignment]
    reassembler: Optional[Reassembler] = None
    triage_router: TriageRouter = field(default=None)  # type: ignore[assignment]
    diagnostics: DiagnosticEngine = field(default=None)  # type: ignore[assignment]

    degraded_mode: bool = False
    _last_recover_response: Optional[object] = None
    repair_bridge: Optional[object] = None
    resurrection_bridge: Optional[object] = None

    # Back-reference for GUI cancel token (ephemeral)
    _gui_cancel_token: Optional[object] = None

    def __post_init__(self):
        # Active groups default
        if not self.active_groups:
            self.active_groups = {name: [] for name in self.class_map.values()}
        # Clusterer / reassembler
        torch_device = "cpu"
        if gpu_enabled():
            try:
                import torch

                if torch.cuda.is_available():
                    torch_device = "cuda"
            except Exception:
                torch_device = "cpu"
        if self.clusterer is None:
            self.clusterer = FragmentClusterer(device=torch_device)
        # Degraded check
        if not self.classifier_path.exists() or not self.sequencer_path.exists():
            logger.warning(
                f"AI models not found at {self.classifier_path} or {self.sequencer_path}. "
                "Entering degraded mode (Magic Byte only)."
            )
            self.degraded_mode = True
            self.reassembler = None
        else:
            try:
                self.reassembler = Reassembler(
                    str(self.classifier_path),
                    str(self.sequencer_path),
                    device=torch_device,
                )
            except Exception as e:
                logger.warning(f"Failed to load reassembler models: {e}. Degraded mode.")
                self.degraded_mode = True
                self.reassembler = None
        if self.triage_router is None:
            self.triage_router = TriageRouter(HEALTHY_THRESHOLD, CORRUPT_THRESHOLD)
        if self.diagnostics is None:
            self.diagnostics = DiagnosticEngine()

    def reset_groups(self):
        """Clear active_groups for a new scan."""
        self.active_groups = {name: [] for name in self.class_map.values()}
        self.reporter = None
        self._last_recover_response = None

    # --- Ports (A1-1) ---
    def fragment_store(self):
        from src.services.ports import FilesystemFragmentStore

        if not self.output_dir:
            raise ValueError("RecoverySession: output_dir not set")
        return FilesystemFragmentStore(self.output_dir, session=self)

    def artifact_store(self):
        from src.services.ports import FilesystemArtifactStore

        return FilesystemArtifactStore()
