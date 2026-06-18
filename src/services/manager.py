import os
import fcntl
import shutil
import json
import time
from pathlib import Path
from typing import Callable, Optional, List

from src.config import CLASSIFIER_PATH, SEQUENCER_PATH, REPAIRER_PATH, MAX_RECOVERY_SIZE_MB
from src.utils.pipeline import ProcessingPipeline
from src.utils.clusterer import FragmentClusterer
from src.utils.reassembler import Reassembler
from src.utils.validators import get_validator
from src.utils.reporter import ScanReporter, ForensicReporter
from src.services.bridge import LocalBackend, RepairBridge
from src.utils.logger import logger
from src.services.metadata_scraper import MFTScraper
from src.utils.security import validate_output_path, validate_writable_file_path

class UndeletionManager:
    """
    Central orchestrator for the undeletion process.
    Decouples core logic from CLI/UI/MCP.
    """
    def __init__(self, classifier_path=CLASSIFIER_PATH, sequencer_path=SEQUENCER_PATH):
        self.classifier_path = Path(classifier_path)
        self.sequencer_path = Path(sequencer_path)
        
        # Check if models exist, if not, we'll run in degraded mode
        self.degraded_mode = False
        if not self.classifier_path.exists() or not self.sequencer_path.exists():
            logger.warning(f"AI models not found at {self.classifier_path} or {self.sequencer_path}. Entering degraded mode (Magic Byte only).")
            self.degraded_mode = True
            
        self.clusterer = FragmentClusterer()
        
        if not self.degraded_mode:
            self.reassembler = Reassembler(str(self.classifier_path), str(self.sequencer_path))
        else:
            self.reassembler = None
            
        self.repair_bridge = None
        
        # Internal state
        self.class_map = {1: "jpeg", 2: "png", 3: "text", 4: "zip", 5: "docx", 6: "mp4"}
        self.active_groups = {name: [] for name in self.class_map.values()} # Now stores block indices
        self.reporter = None
        self.forensic_reporter = None
        self.output_dir = None

    def _get_fragment_path(self, class_name: str, block_idx: int) -> Path:
        if not self.output_dir:
            return None
        return Path(self.output_dir) / ".fragments" / class_name / f"{block_idx}.bin"

    def _save_fragment(self, class_name: str, block_idx: int, data: bytes):
        path = self._get_fragment_path(class_name, block_idx)
        if path:
            path.write_bytes(data)


    def _load_fragment(self, class_name: str, block_idx: int) -> bytes:
        path = self._get_fragment_path(class_name, block_idx)
        if path and path.exists():
            return path.read_bytes()
        return b""

    def enable_ai_repair(self, model_path=REPAIRER_PATH):
        if Path(model_path).exists():
            backend = LocalBackend(str(model_path))
            self.repair_bridge = RepairBridge(backend)
            logger.info(f"AI repair bridge enabled with model: {model_path}")
            return True
        logger.warning(f"Repair model not found: {model_path}")
        return False

    def repair_header_for_file(self, file_path: str, file_type: str) -> str:
        """
        Reads a file, uses the AI repair bridge to hallucinate its missing header,
        validates the repaired result, and writes it back to disk only if valid.
        Returns a status message string.
        """
        if not self.repair_bridge:
            return "Error: AI repair bridge is not initialized. Call enable_ai_repair() first."

        try:
            safe_path = validate_writable_file_path(file_path)
        except ValueError as e:
            return str(e)

        path = Path(safe_path)
        if not path.exists():
            return f"Error: File not found: {file_path}"

        data = path.read_bytes()
        fragment_hex = data[:256].hex()

        header_hex = self.repair_bridge.repair_header(fragment_hex, file_type)
        if not header_hex:
            return f"AI model could not generate a valid header for {file_type} file."

        try:
            header_bytes = bytes.fromhex(header_hex)
        except ValueError:
            return "Error: AI returned invalid hex data for the header."

        repaired_data = header_bytes + data

        validator = get_validator(file_type)
        score = None
        if validator:
            score = validator.validate(repaired_data)
            if score < 0.3:
                logger.warning(f"Post-repair validation failed for {file_type} (score={score:.2f}). Not saving.")
                return f"Validation failed: AI-generated header produced invalid {file_type} (score: {score:.2f}). File not saved."

        repaired_path = path.with_suffix(f".repaired{path.suffix}")
        repaired_path.write_bytes(repaired_data)

        score_str = f"{score:.2f}" if score is not None else "N/A"
        return f"Successfully repaired header (score: {score_str}). Saved to: {repaired_path}"

    def run_metadata_scan(self, image_path: str):
        """Scans for filesystem metadata (NTFS MFT) to find deleted file names."""
        scraper = MFTScraper(image_path)
        metadata = scraper.scrape()
        deleted_files = [f for f in metadata if f["is_deleted"]]
        logger.info(f"Metadata scan found {len(deleted_files)} deleted file records.")
        return deleted_files

    def get_image_metadata(self, image_path: str):
        """Returns metadata about the disk image without starting a scan."""
        from src.utils.disk_ops import DiskImageReader
        with DiskImageReader(image_path) as reader:
            return {
                "total_blocks": reader.total_blocks,
                "file_size": reader.file_size,
                "block_size": reader.block_size
            }

    def _reassemble_cluster(self, cluster_blocks: List[bytes], class_name: str, use_genetic: bool = False) -> bytes:
        """Reassemble a cluster, using naive concatenation when AI models are unavailable."""
        if self.degraded_mode or self.reassembler is None:
            if use_genetic:
                logger.warning(
                    "Genetic reassembly unavailable in degraded mode; using block concatenation."
                )
            return b"".join(cluster_blocks)
        if use_genetic:
            return self.reassembler.reassemble_genetic(cluster_blocks, class_name)
        return self.reassembler.reassemble_file(cluster_blocks, class_name)

    def run_scan_only(self, image_path: str, columns: int = 64, output_dir: Optional[str] = None) -> str:
        """
        Run the pipeline in scan-only mode and return a visual disk map string.
        Used by the MCP server's scan_disk_image tool.
        """
        self.run_scan(image_path, reporter=ScanReporter(0, columns=columns), output_dir=output_dir)
        return self.get_map_string()

    def run_scan(self, image_path: str, 
                 on_progress: Optional[Callable[[int], None]] = None,
                 on_fragment: Optional[Callable[[int, int, bytes], None]] = None,
                 reporter: Optional[ScanReporter] = None,
                 checkpoint_path: Optional[str] = None,
                 output_dir: Optional[str] = None):
        """
        Runs only the scanning and triage phase, populating self.active_groups (with indices).
        Saves fragments to disk in output_dir/.fragments/
        """
        image_path = Path(image_path).resolve()
        if not image_path.exists():
            logger.error(f"Disk image not found: {image_path}")
            raise FileNotFoundError(f"Disk image not found: {image_path}")

        logger.info(f"Starting scan for image: {image_path}")

        self.output_dir = validate_output_path(output_dir or "recovered_files")
        os.makedirs(self.output_dir, exist_ok=True)

        # Pre-create fragment directories
        fragments_root = Path(self.output_dir) / ".fragments"
        fragments_root.mkdir(parents=True, exist_ok=True)
        for class_name in self.class_map.values():
            (fragments_root / class_name).mkdir(parents=True, exist_ok=True)

        pipeline = ProcessingPipeline(image_path, str(self.classifier_path))

        
        if reporter:
            from src.utils.disk_ops import DiskImageReader
            with DiskImageReader(image_path) as reader:
                reporter.total_blocks = reader.total_blocks
                reporter.map_data = bytearray(reader.total_blocks)
            self.reporter = reporter

        self.active_groups = {name: [] for name in self.class_map.values()}
        start_block = 0
        
        if checkpoint_path and os.path.exists(checkpoint_path):
            with open(checkpoint_path, "r") as f:
                ckpt_data = json.load(f)
                if self.reporter and "reporter" in ckpt_data and ckpt_data["reporter"]:
                    raw = ckpt_data["reporter"]["map_data"]
                    if isinstance(raw, list):
                        if raw and isinstance(raw[0], str):
                            from src.utils.reporter import _CHAR_TO_MAP, MAP_UNKNOWN
                            self.reporter.map_data = bytearray(_CHAR_TO_MAP.get(c, MAP_UNKNOWN) for c in raw)
                        else:
                            self.reporter.map_data = bytearray(raw)
                for class_name, indices in ckpt_data["active_groups"].items():
                    self.active_groups[class_name] = indices
                start_block = ckpt_data.get("last_block", 0)

        processed_count = 0
        checkpoint_interval = int(os.getenv("UNDELETE_CHECKPOINT_INTERVAL", 10000))
        
        for original_idx, label, block_bytes in pipeline.run(start_block=start_block):
            if self.reporter:
                self.reporter.update(original_idx, label)
            
            if label in self.class_map:
                class_name = self.class_map[label]
                self.active_groups[class_name].append(original_idx)
                self._save_fragment(class_name, original_idx, block_bytes)
            
            if on_fragment:
                on_fragment(original_idx, label, block_bytes)
            
            processed_count += 1
            if processed_count % 100000 == 0:
                logger.info(f"Scan progress: {original_idx} blocks processed...")
            
            if on_progress and processed_count % 100 == 0:
                on_progress(100)
            
            if checkpoint_path and processed_count % checkpoint_interval == 0:
                self._save_state(checkpoint_path, original_idx, self.active_groups, self.reporter)

        if self.reporter and checkpoint_path:
            self._save_state(checkpoint_path, self.reporter.total_blocks, self.active_groups, self.reporter)


    def run_reassembly(self, output_dir: str, use_genetic: bool = False):
        """
        Runs the clustering and reassembly phase using data in self.active_groups (indices).
        Implements safety valves for disk space.
        """
        logger.info(f"Starting reassembly phase in {output_dir}")
        output_dir = validate_output_path(output_dir)
        os.makedirs(output_dir, exist_ok=True)
        self.output_dir = output_dir
        results = []
        total_recovered_bytes = 0
        max_bytes = MAX_RECOVERY_SIZE_MB * 1024 * 1024

        # 0. Disk Space Guard (Safety Valve)
        usage = shutil.disk_usage(output_dir)
        if usage.free < max_bytes:
            error_msg = f"Insufficient disk space on {output_dir}. Required: {MAX_RECOVERY_SIZE_MB}MB, Available: {usage.free // (1024*1024)}MB"
            logger.error(error_msg)
            raise IOError(error_msg)

        for class_name, group_indices in self.active_groups.items():
            if not group_indices:
                continue
            
            group_indices.sort()
            
            group_blocks = [self._load_fragment(class_name, idx) for idx in group_indices]
            
            clusters = self.clusterer.cluster(group_blocks, indices=group_indices)
            for cid, local_indices in clusters.items():
                if cid == -1:
                    continue
                cluster_blocks = [group_blocks[i] for i in local_indices]
                
                data = self._reassemble_cluster(cluster_blocks, class_name, use_genetic=use_genetic)
                
                if total_recovered_bytes + len(data) > max_bytes:
                    logger.warning(f"Safety limit reached ({MAX_RECOVERY_SIZE_MB}MB). Stopping recovery.")
                    return results

                if self.repair_bridge:
                    header = self.repair_bridge.repair_header(cluster_blocks[0].hex(), class_name)
                    if header:
                        try:
                            data = bytes.fromhex(header) + data
                        except ValueError:
                            pass
                
                validator = get_validator(class_name)
                score = validator.validate(data)
                
                fname = f"recovered_{cid}.{class_name}"
                fpath = Path(output_dir) / fname
                with open(fpath, "wb") as f:
                    f.write(data)
                
                total_recovered_bytes += len(data)
                results.append({"filename": fname, "type": class_name, "integrity": score})
                
                if self.forensic_reporter:
                    self.forensic_reporter.add_finding(fname, class_name, score, len(data))
            
            del group_blocks
        
        # Save formal forensic report
        if self.forensic_reporter:
            report_path = Path(output_dir) / "recovery_audit.json"
            self.forensic_reporter.save_report(str(report_path))
            logger.info(f"Forensic report generated: {report_path}")
            
        return results

    def get_map_string(self) -> str:
        return self.reporter.get_progress_string() if self.reporter else "No scan data."

    def run_full_recovery(self, image_path: str, output_dir: str, 
                          on_progress: Optional[Callable[[int], None]] = None,
                          on_fragment: Optional[Callable[[int, int, bytes], None]] = None,
                          reporter: Optional[ScanReporter] = None,
                          use_genetic: bool = False,
                          checkpoint_path: Optional[str] = None,
                          skip_scan: bool = False):
        
        # 0. Path Resolution & Security Validation
        try:
            output_path = Path(validate_output_path(output_dir))
        except ValueError as e:
            logger.error(str(e))
            raise
            
        os.makedirs(output_path, exist_ok=True)
        prior_scan_dir = self.output_dir
        self.output_dir = str(output_path)
        
        # 0. Locking - Fixed race condition and improved stale lock detection
        lock_path = output_path / ".undeletion.lock"

        # Check for stale lock file: If it exists but isn't actually locked by another process
        if lock_path.exists():
            try:
                with open(lock_path, "a") as f:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    # If we got here, it's not locked. Cleanup.
                    fcntl.flock(f, fcntl.LOCK_UN)
                os.remove(lock_path)
            except (BlockingIOError, OSError):
                # It is genuinely locked
                pass

        # PROACTIVE CLEANUP: Ensure scratch is sane
        from src.utils.cleanup import cleanup_scratch_directory
        cleanup_scratch_directory(self.output_dir, max_age_seconds=86400) # Clean files older than 24h

        lock_file = open(lock_path, "a+") # Use a+ to avoid truncation before lock
        try:
            # Advisory lock (tied to FD, released on process death)
            fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)

            # Now safe to truncate and write our PID
            lock_file.seek(0)
            lock_file.truncate()
            lock_file.write(f"PID: {os.getpid()}\n")
            lock_file.flush()
            logger.debug(f"Acquired lock: {lock_path}")
            # 0. Forensic Initialization (Calculate Source Hash)
            from src.utils.disk_ops import DiskImageReader
            with DiskImageReader(image_path) as reader:
                source_hash = reader.calculate_hash()
            self.forensic_reporter = ForensicReporter(image_path, source_hash, output_path)
            
        except BlockingIOError:
            existing_pid = "Unknown"
            pid_alive = False
            try:
                with open(lock_path, "r") as lf:
                    content = lf.read()
                    if "PID:" in content:
                        existing_pid = content.split("PID:")[1].strip()
                        try:
                            pid_int = int(existing_pid)
                            os.kill(pid_int, 0)
                            pid_alive = True
                        except (ProcessLookupError, ValueError, PermissionError):
                            pid_alive = False
            except Exception:
                pass
            
            lock_file.close()
            
            if not pid_alive and existing_pid != "Unknown":
                logger.warning(f"Stale lock detected (PID {existing_pid} not running). Removing lock file.")
                try:
                    os.remove(lock_path)
                except OSError:
                    pass
                return self.run_full_recovery(
                    image_path, output_dir, on_progress, on_fragment,
                    reporter, use_genetic, checkpoint_path, skip_scan
                )
            
            error_msg = f"Lock contention: Another process (PID {existing_pid}) is already using {output_path}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        try:
            if skip_scan:
                if not any(self.active_groups.values()):
                    raise RuntimeError(
                        "skip_scan requested but no scan results are available. Run a scan first."
                    )
                if prior_scan_dir != str(output_path):
                    logger.warning(
                        "skip_scan ignored: fragment directory %s does not match output %s",
                        prior_scan_dir,
                        output_path,
                    )
                    self.run_scan(
                        image_path, on_progress, on_fragment, reporter,
                        checkpoint_path, output_dir=self.output_dir,
                    )
                else:
                    logger.info("Skipping scan phase; reusing cached fragment data.")
            else:
                self.run_scan(
                    image_path, on_progress, on_fragment, reporter,
                    checkpoint_path, output_dir=self.output_dir,
                )
            return self.run_reassembly(self.output_dir, use_genetic)
        finally:
            # Release lock
            try:
                fcntl.flock(lock_file, fcntl.LOCK_UN)
                lock_file.close()
                if os.path.exists(lock_path):
                    os.remove(lock_path)
            except Exception as e:
                logger.warning(f"Error during lock cleanup: {e}")

    def _save_state(self, checkpoint_path: str, last_block: int, active_groups: dict, reporter=None):
        """Saves current recovery progress to a JSON file atomically."""
        state = {
            "last_block": last_block,
            "active_groups": active_groups,
            "reporter": {"map_data": list(reporter.map_data)} if reporter else None,
            "timestamp": time.time()
        }
        temp_path = f"{checkpoint_path}.tmp"
        try:
            with open(temp_path, "w") as f:
                json.dump(state, f, indent=4)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, checkpoint_path)
        except Exception as e:
            logger.error(f"Failed to save checkpoint: {e}")
            if os.path.exists(temp_path):
                os.remove(temp_path)
