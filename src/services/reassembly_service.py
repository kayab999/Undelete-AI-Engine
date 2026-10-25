"""
Phase service extracted from UndeletionManager (behavior-preserving split).
Accesses session state via self.m (UndeletionManager facade).
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import List, Optional, TYPE_CHECKING

from src.config import (
    MIN_FREE_DISK_MB,
    CORRUPT_THRESHOLD,
    MAX_FRAGMENTS,
)
from src.utils.validators import get_validator
from src.services.triage_router import TriageBucket
from src.models.ipc_contracts import (
    RecoverResponse,
    RecoveredFileEntry,
)
from src.utils.logger import logger
from src.utils.security import (
    validate_output_path,
)
from src.utils.io_atomic import write_atomic, write_text_atomic
from src.services.phase_common import (
    optional_output_lock,
)

if TYPE_CHECKING:
    from src.services.manager import UndeletionManager


class ReassemblyService:
    """Phase implementation; session state lives on self.m (via RecoverySession)."""

    def __init__(self, manager: UndeletionManager):
        self.m = manager
        self.session = getattr(manager, "session", manager)

    def _recover_response_path(self, output_dir: str) -> Path:
        audit = self.m.audit
        path_fn = getattr(audit, "recover_response_path", None) or getattr(
            audit, "_recover_response_path"
        )
        return path_fn(output_dir)

    def _manifest_path(self, output_dir: str) -> Path:
        audit = self.m.audit
        path_fn = getattr(audit, "manifest_path", None) or getattr(
            audit, "_manifest_path"
        )
        return path_fn(output_dir)

    def _save_recover_response(self, output_dir: str, response: RecoverResponse) -> None:
        path = self._recover_response_path(output_dir)
        write_text_atomic(path, response.model_dump_json(indent=2))

    def _load_recover_response(self, output_dir: str) -> RecoverResponse | None:
        path = self._recover_response_path(output_dir)
        if not path.exists():
            return None
        return RecoverResponse.model_validate_json(path.read_text())

    def get_recover_response(self, output_dir: str) -> RecoverResponse | None:
        # P2-6: do not return in-memory response for a different output_dir
        # Use session directly (not self.m._private) to avoid session-bag probe
        sess = getattr(self.m, "session", self.m)
        if sess._last_recover_response:
            try:
                cached = os.path.realpath(sess._last_recover_response.output_dir)
                req = os.path.realpath(str(Path(output_dir).resolve()))
                if cached == req:
                    return sess._last_recover_response
            except Exception as e:
                logger.debug(f"_get_recover_response cache compare failed for {output_dir}: {e}")
            # Different dir — fall through to load from disk
        loaded = self._load_recover_response(output_dir)
        if loaded:
            sess._last_recover_response = loaded
        return loaded

    def _get_recover_response(self, output_dir: str) -> RecoverResponse | None:
        return self.get_recover_response(output_dir)

    def _bucket_path(self, output_dir: str, bucket: TriageBucket) -> Path:
        path = Path(output_dir) / self.m.triage_router.bucket_dir(bucket)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _score_recovered_data(self, data: bytes, class_name: str) -> tuple[str, float, TriageBucket]:
        """Score assembled data, inferring type from content when CNN bucket was wrong."""
        from src.utils.heuristic_classifier import infer_file_type

        inferred = infer_file_type(data)
        effective_type = class_name
        validator = get_validator(class_name)
        score = validator.validate(data) if validator else 0.0

        if inferred and inferred != class_name:
            alt_validator = get_validator(inferred)
            if alt_validator:
                alt_score = alt_validator.validate(data)
                if alt_score > score:
                    score = alt_score
                    effective_type = inferred

        bucket = self.m.triage_router.classify(score)
        if bucket == TriageBucket.UNRECOVERABLE and inferred:
            alt_validator = get_validator(inferred)
            salvage_score = alt_validator.validate(data) if alt_validator else 0.0
            if salvage_score >= CORRUPT_THRESHOLD:
                bucket = TriageBucket.CORRUPTED
                score = salvage_score
                effective_type = inferred

        return effective_type, score, bucket

    @staticmethod
    def _is_physically_contiguous(indices: List[int], max_gap: int = 1) -> bool:
        if len(indices) <= 1:
            return True
        ordered = sorted(indices)
        return all(b - a <= max_gap for a, b in zip(ordered, ordered[1:]))

    def _reassemble_cluster(
        self,
        cluster_blocks: List[bytes],
        class_name: str,
        use_genetic: bool = False,
        cluster_indices: Optional[List[int]] = None,
    ) -> bytes:
        """Reassemble a cluster; prefer disk order when fragments are contiguous."""
        if cluster_indices and self._is_physically_contiguous(cluster_indices):
            ordered_blocks = [block for _, block in sorted(zip(cluster_indices, cluster_blocks))]
            return b"".join(ordered_blocks)

        if self.m.degraded_mode or self.m.reassembler is None:
            if use_genetic:
                logger.warning("Genetic reassembly unavailable in degraded mode; using block concatenation.")
            return b"".join(cluster_blocks)
        if use_genetic:
            return self.m.reassembler.reassemble_genetic(cluster_blocks, class_name)
        return self.m.reassembler.reassemble_file(cluster_blocks, class_name)

    def run_reassembly(
        self,
        output_dir: str,
        use_genetic: bool = False,
        *,
        _lock_held: bool = False,
    ) -> RecoverResponse:
        """
        Runs clustering and reassembly, triages into healthy/corrupted/unrecoverable.
        Phase 2 resurrection is separate — no inline AI repair during reassembly.
        """
        logger.info(f"Starting reassembly phase in {output_dir}")
        output_dir = validate_output_path(output_dir)
        os.makedirs(output_dir, exist_ok=True)
        with optional_output_lock(output_dir, "reassembly", _lock_held):
            return self._run_reassembly_unlocked(output_dir, use_genetic=use_genetic)

    def _run_reassembly_unlocked(self, output_dir: str, use_genetic: bool = False) -> RecoverResponse:
        self.m.output_dir = output_dir

        for bucket in TriageBucket:
            self._bucket_path(output_dir, bucket)
        (Path(output_dir) / "resurrected").mkdir(parents=True, exist_ok=True)
        (Path(output_dir) / "still_broken").mkdir(parents=True, exist_ok=True)

        file_entries: list[RecoveredFileEntry] = []
        counts = {b.value: 0 for b in TriageBucket}
        total_recovered_bytes = 0

        # Read env at call time; GUI settings mutate it after config import.
        from src import config as _cfg

        try:
            max_recovery_mb = int(
                os.getenv("UNDELETE_MAX_RECOVERY_MB", str(_cfg.MAX_RECOVERY_SIZE_MB))
            )
        except ValueError:
            max_recovery_mb = _cfg.MAX_RECOVERY_SIZE_MB
        max_bytes = max_recovery_mb * 1024 * 1024
        file_seq = 0
        stop_recovery = False

        # Free-space gate: require a modest floor, not the full recovery cap.
        # Cap still enforced incrementally via total_recovered_bytes.
        usage = shutil.disk_usage(output_dir)
        min_free = MIN_FREE_DISK_MB * 1024 * 1024
        # If fragments already on disk, estimate remaining work ~ fragment total (bounded).
        frag_root = Path(output_dir) / ".fragments"
        planned = 0
        if frag_root.is_dir():
            for p in frag_root.rglob("*.bin"):
                try:
                    planned += p.stat().st_size
                except OSError:
                    pass
        planned = min(planned, max_bytes) if planned else min_free
        required_free = max(min_free, min(planned, max_bytes // 4 if max_bytes else min_free))
        if usage.free < required_free:
            error_msg = (
                f"Insufficient disk space on {output_dir}. "
                f"Required free: ~{required_free // (1024 * 1024)}MB "
                f"(min_floor={MIN_FREE_DISK_MB}MB, recovery_cap={max_recovery_mb}MB), "
                f"Available: {usage.free // (1024 * 1024)}MB"
            )
            logger.error(error_msg)
            raise IOError(error_msg)

        rejected: list[dict] = []
        truncation_events: list[dict] = []

        def _emit_recovered(
            data: bytes,
            class_name: str,
            cluster_tag: str,
            source_blocks: Optional[List[int]] = None,
        ) -> bool:
            """Write one recovered candidate. Returns False if safety limit hit."""
            nonlocal total_recovered_bytes, file_seq, stop_recovery
            if total_recovered_bytes + len(data) > max_bytes:
                logger.error(
                    f"Recovery cap exceeded ({max_recovery_mb}MB) at {cluster_tag} "
                    f"({len(data)} bytes would exceed {max_bytes}). Aborting recovery."
                )
                # P1-11: persist skipped cluster for audit, then fail loud (no silent success)
                rejected.append(
                    {
                        "class_name": class_name,
                        "cluster_tag": cluster_tag,
                        "size": len(data),
                        "reason": "recovery_cap_exceeded",
                        "suspected_stage": "reassembly",
                        "junk_like": False,
                        "format_hint": class_name,
                        "integrity_score": 0.0,
                    }
                )
                # Write partial rejections immediately so audit survives the exception
                try:
                    reject_path = Path(output_dir) / "candidate_rejections.json"
                    write_text_atomic(
                        reject_path,
                        json.dumps(
                            {
                                "version": "1",
                                "count": len(rejected),
                                "rejections": rejected,
                                "policy": "minimum_format_evidence_before_write",
                            },
                            indent=2,
                        )
                        + "\n",
                    )
                except Exception as e:
                    logger.warning(f"Failed to write candidate_rejections audit for cap exceed: {e}")
                raise IOError(
                    f"Recovery cap {max_recovery_mb}MB exceeded at {cluster_tag} "
                    f"(stored {total_recovered_bytes // (1024*1024)}MB, next {len(data)} bytes). "
                    f"Raise UNDELETE_MAX_RECOVERY_MB or reduce scope. Partial output in {output_dir}."
                )

            from src.utils.candidate_evidence import assess_candidate

            decision = assess_candidate(data, class_name)
            effective_type, score, bucket = self._score_recovered_data(data, class_name)

            # Minimum format evidence is the write gate.  Do not add a second
            # "integrity score" gate: header-wiped but structurally real single
            # block files legitimately score 0 on signature-based validators.
            if not decision.write:
                reason = decision.reason
                stage = decision.suspected_stage
                junk_like = decision.junk_like
                logger.info(
                    "Candidate rejected (no write): class=%s tag=%s reason=%s stage=%s score=%.3f",
                    class_name,
                    cluster_tag,
                    reason,
                    stage,
                    score,
                )
                rejected.append(
                    {
                        "class_name": class_name,
                        "cluster_tag": cluster_tag,
                        "size": len(data),
                        "reason": reason,
                        "suspected_stage": stage,
                        "junk_like": junk_like,
                        "format_hint": decision.format_hint,
                        "integrity_score": round(score, 4),
                    }
                )
                return True  # continue scanning other clusters

            file_seq += 1
            # Unique across class groups — avoids recovered_0.text collisions
            fname = f"recovered_{file_seq:04d}_{class_name}_{cluster_tag}.{effective_type}"
            bucket_dir = self._bucket_path(output_dir, bucket)
            fpath = bucket_dir / fname
            write_atomic(fpath, data)

            total_recovered_bytes += len(data)
            entry = RecoveredFileEntry(
                filename=fname,
                type=effective_type,
                integrity=score,
                bucket=bucket.value,
                path=str(fpath),
                source_blocks=sorted(source_blocks) if source_blocks else None,
            )
            file_entries.append(entry)
            counts[bucket.value] += 1

            if self.m.forensic_reporter:
                self.m.forensic_reporter.add_finding(
                    fname, effective_type, score, len(data), bucket=bucket.value
                )
            return True

        def _guard_reassembly_size(
            blocks: list[bytes], class_name: str, cluster_tag: str
        ) -> None:
            planned = sum(len(b) for b in blocks)
            if total_recovered_bytes + planned <= max_bytes:
                return
            rejected.append(
                {
                    "class_name": class_name,
                    "cluster_tag": cluster_tag,
                    "size": planned,
                    "reason": "recovery_cap_exceeded_before_reassembly",
                    "suspected_stage": "reassembly",
                    "junk_like": False,
                    "format_hint": class_name,
                    "integrity_score": 0.0,
                }
            )
            try:
                reject_path = Path(output_dir) / "candidate_rejections.json"
                write_text_atomic(
                    reject_path,
                    json.dumps(
                        {
                            "version": "1",
                            "count": len(rejected),
                            "rejections": rejected,
                            "policy": "minimum_format_evidence_before_write",
                        },
                        indent=2,
                    )
                    + "\n",
                )
            except Exception as e:
                logger.warning(f"Failed to write candidate_rejections audit for cap exceed: {e}")
            raise IOError(
                f"Recovery cap {max_recovery_mb}MB would be exceeded at {cluster_tag} "
                f"(stored {total_recovered_bytes // (1024*1024)}MB, next {planned} bytes). "
                f"Raise UNDELETE_MAX_RECOVERY_MB or reduce scope. Partial output in {output_dir}."
            )

        for class_name, group_indices in self.m.active_groups.items():
            # P1-7: cooperative cancel (GUI reassembly must respect cancel)
            _cancel = getattr(self.m, "_gui_cancel_token", None)
            if callable(_cancel) and _cancel():
                raise InterruptedError("Reassembly cancelled by user")
            if stop_recovery:
                break
            if not group_indices:
                continue

            group_indices.sort()
            loader = getattr(self.m.scan, "load_fragment", None) or getattr(
                self.m.scan, "_load_fragment"
            )
            group_blocks = [loader(class_name, idx) for idx in group_indices]
            clusters = self.m.clusterer.cluster(group_blocks, indices=group_indices)

            for cid, local_indices in clusters.items():
                if stop_recovery:
                    break
                # DBSCAN noise (cid=-1): do not drop. Group into contiguous disk runs
                # so single-block files are kept and multi-block files that failed
                # semantic clustering still reassemble in physical order.
                if cid == -1:
                    ordered_local = sorted(local_indices, key=lambda i: group_indices[i])
                    runs: list[list[int]] = []
                    current_run: list[int] = []
                    for local_i in ordered_local:
                        if not current_run:
                            current_run = [local_i]
                        elif group_indices[local_i] == group_indices[current_run[-1]] + 1:
                            current_run.append(local_i)
                        else:
                            runs.append(current_run)
                            current_run = [local_i]
                    if current_run:
                        runs.append(current_run)

                    for run_i, run in enumerate(runs):
                        if stop_recovery:
                            break
                        run_blocks = [group_blocks[i] for i in run]
                        run_indices = [group_indices[i] for i in run]
                        # P2-10: structured truncation audit
                        if len(run_blocks) > MAX_FRAGMENTS:
                            truncation_events.append(
                                {
                                    "class_name": class_name,
                                    "cluster_tag": f"noise{run_i}",
                                    "original_fragments": len(run_blocks),
                                    "truncated_to": MAX_FRAGMENTS,
                                    "cluster_id": int(cid),
                                    "indices": run_indices[:5],
                                }
                            )
                            run_blocks = run_blocks[:MAX_FRAGMENTS]
                            run_indices = run_indices[:MAX_FRAGMENTS]
                        _guard_reassembly_size(run_blocks, class_name, f"noise{run_i}")
                        data = self._reassemble_cluster(
                            run_blocks,
                            class_name,
                            use_genetic=False,
                            cluster_indices=run_indices,
                        )
                        if not _emit_recovered(
                            data, class_name, f"noise{run_i}", source_blocks=run_indices
                        ):
                            break
                    continue

                cluster_blocks = [group_blocks[i] for i in local_indices]
                cluster_indices = [group_indices[i] for i in local_indices]
                if len(cluster_blocks) > MAX_FRAGMENTS:
                    truncation_events.append(
                        {
                            "class_name": class_name,
                            "cluster_tag": f"c{cid}",
                            "original_fragments": len(cluster_blocks),
                            "truncated_to": MAX_FRAGMENTS,
                            "cluster_id": int(cid),
                            "indices": cluster_indices[:5],
                        }
                    )
                    # Keep deterministic physical order before truncating.
                    order = sorted(range(len(cluster_blocks)), key=lambda i: cluster_indices[i])
                    cluster_blocks = [cluster_blocks[i] for i in order[:MAX_FRAGMENTS]]
                    cluster_indices = [cluster_indices[i] for i in order[:MAX_FRAGMENTS]]
                _guard_reassembly_size(cluster_blocks, class_name, f"c{cid}")
                data = self._reassemble_cluster(
                    cluster_blocks,
                    class_name,
                    use_genetic=use_genetic,
                    cluster_indices=cluster_indices,
                )
                if not _emit_recovered(
                    data, class_name, f"c{cid}", source_blocks=cluster_indices
                ):
                    break

            del group_blocks

        if self.m.forensic_reporter:
            report_path = Path(output_dir) / "recovery_audit.json"
            self.m.forensic_reporter.save_report(str(report_path))
            logger.info(f"Forensic report generated: {report_path}")

        manifest_path = self._manifest_path(output_dir)
        response = RecoverResponse(
            healthy_count=counts["healthy"],
            corrupted_count=counts["corrupted"],
            unrecoverable_count=counts["unrecoverable"],
            output_dir=output_dir,
            manifest_path=str(manifest_path),
            files=file_entries,
        )
        # Use session for per-run state (avoid self.m._private probe)
        sess = getattr(self.m, "session", self.m)
        sess._last_recover_response = response
        self._save_recover_response(output_dir, response)

        if counts["corrupted"] > 0 or counts["unrecoverable"] > 0:
            self.m.audit.build_corruption_manifest(output_dir, include_unrecoverable=counts["unrecoverable"] > 0)

        # Persist reject log for false-file forensics / explainability
        if rejected:
            reject_path = Path(output_dir) / "candidate_rejections.json"
            write_text_atomic(
                reject_path,
                json.dumps(
                    {
                        "version": "1",
                        "count": len(rejected),
                        "rejections": rejected,
                        "policy": "minimum_format_evidence_before_write",
                    },
                    indent=2,
                )
                + "\n",
            )
            logger.info("Wrote %s candidate rejection(s) to %s", len(rejected), reject_path)

        # P2-10: structured truncation audit
        if truncation_events:
            trunc_path = Path(output_dir) / "cluster_truncation_audit.json"
            write_text_atomic(
                trunc_path,
                json.dumps(
                    {
                        "version": "1",
                        "truncated_clusters": len(truncation_events),
                        "max_fragments": MAX_FRAGMENTS,
                        "events": truncation_events,
                    },
                    indent=2,
                )
                + "\n",
            )
            logger.warning(
                "Cluster truncation: %s cluster(s) truncated to %s fragments (audit: %s)",
                len(truncation_events),
                MAX_FRAGMENTS,
                trunc_path,
            )

        return response

