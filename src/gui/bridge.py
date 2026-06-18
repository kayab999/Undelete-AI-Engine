"""
Bridge to connect the GUI to the UndeletionManager backend using QThread.
Ensures the UI does not freeze during heavy IO or AI tasks.
"""

from PySide6.QtCore import QThread, Signal
from src.services.manager import UndeletionManager
from src.utils.reporter import (
    MAP_UNMAPPED, MAP_JPEG, MAP_PNG, MAP_TEXT, MAP_DISCARDED,
    _LABEL_TO_BYTE,
)
from src.utils.logger import logger

class ScanWorker(QThread):
    """
    Background thread that runs the actual undeletion scan/recovery.
    Communicates with the GUI via signals.
    """
    started_scan = Signal(int)
    progress_update = Signal(int, bytearray, int, int, int)
    scan_completed = Signal(list)
    scan_error = Signal(str)

    def __init__(self, manager: UndeletionManager, image_path: str, output_dir: str):
        super().__init__()
        self.manager = manager
        self.image_path = image_path
        self.output_dir = output_dir
        self.is_cancelled = False
        self.is_paused = False
        self._last_progress = (0, bytearray(), 0, 0, 0)

    def run(self):
        try:
            meta = self.manager.get_image_metadata(self.image_path)
            total = meta["total_blocks"]
            self.started_scan.emit(total)

            map_data = bytearray(total)
            jpeg_count = 0
            png_count = 0
            text_count = 0

            def on_fragment_found(block_idx, label, data):
                nonlocal jpeg_count, png_count, text_count
                if self.is_cancelled:
                    raise InterruptedError("Scan cancelled by user")

                while self.is_paused:
                    self.sleep(1)
                    if self.is_cancelled:
                        raise InterruptedError("Scan cancelled by user")

                byte_val = _LABEL_TO_BYTE.get(label, MAP_DISCARDED if label == -1 else MAP_UNMAPPED)
                map_data[block_idx] = byte_val
                if byte_val == MAP_JPEG:
                    jpeg_count += 1
                elif byte_val == MAP_PNG:
                    png_count += 1
                elif byte_val == MAP_TEXT:
                    text_count += 1

                if block_idx % 100 == 0 or block_idx == total - 1:
                    self._last_progress = (block_idx + 1, bytes(map_data), jpeg_count, png_count, text_count)
                    self.progress_update.emit(block_idx + 1, map_data, jpeg_count, png_count, text_count)

            import os
            checkpoint_path = os.path.join(self.output_dir, "scan_checkpoint.json")

            results = self.manager.run_full_recovery(
                image_path=self.image_path,
                output_dir=self.output_dir,
                on_fragment=on_fragment_found,
                checkpoint_path=checkpoint_path
            )

            if not self.is_cancelled:
                self.scan_completed.emit(results)

        except InterruptedError:
            logger.info("ScanWorker: Scan interrupted by user.")
        except RuntimeError as re:
            logger.error(f"ScanWorker: Manager error: {re}")
            self.scan_error.emit(str(re))
        except Exception as e:
            logger.exception("ScanWorker: Unexpected error during recovery.")
            self.scan_error.emit(f"Unexpected error: {str(e)}")
        finally:
            self._cleanup_models()

    def _cleanup_models(self):
        """Explicitly release PyTorch resources to prevent memory leaks."""
        import gc
        if hasattr(self, 'manager') and self.manager:
            if hasattr(self.manager, 'reassembler') and self.manager.reassembler:
                reasm = self.manager.reassembler
                if hasattr(reasm, 'classifier'):
                    reasm.classifier.cpu()
                    del reasm.classifier
                if hasattr(reasm, 'sequencer'):
                    reasm.sequencer.cpu()
                    del reasm.sequencer
            if hasattr(self.manager, 'clusterer') and self.manager.clusterer:
                clust = self.manager.clusterer
                if hasattr(clust, 'embedder'):
                    clust.embedder.cpu()
                    del clust.embedder
        gc.collect()
        try:
            import torch
            if torch.cuda.is_available():
                torch.cuda.empty_cache()
        except ImportError:
            pass

    def get_last_progress(self):
        """Return last emitted progress for state reconciliation."""
        return self._last_progress

    def cancel(self):
        self.is_cancelled = True

    def pause(self):
        self.is_paused = True

    def resume(self):
        self.is_paused = False
