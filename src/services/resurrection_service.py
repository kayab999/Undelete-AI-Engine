"""
Phase service extracted from UndeletionManager (behavior-preserving split).
Accesses session state via self.m (UndeletionManager facade).
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

from src.config import (
    REPAIRER_PATH,
    REPAIRER_FALLBACK_PATH,
    HEALTHY_THRESHOLD,
    REPAIR_MIN_SCORE,
    REPAIR_N_CTX,
    REPAIR_THREADS,
    API_BOOST_ENABLED,
)
from src.utils.validators import get_validator as _get_validator_impl
from src.repair.backends import CloudBackend, LocalBackend, RepairBridge
from src.repair.rules import apply_rule_repair
from src.repair.resurrection_bridge import ResurrectionBridge
from src.models.ipc_contracts import (
    ResurrectBatchRequest,
    ResurrectBatchResponse,
    RepairResponse,
)
from src.utils.logger import logger
from src.utils.security import (
    validate_output_path,
    validate_writable_file_path,
)
from src.utils.output_lock import holding_output_lock
from src.services.phase_common import optional_output_lock
from src.utils.io_atomic import write_atomic, write_text_atomic

if TYPE_CHECKING:
    from src.services.manager import UndeletionManager


def get_validator(file_type: str):
    """Indirection so tests can patch src.services.manager.get_validator."""
    import src.services.manager as _mgr_mod

    return getattr(_mgr_mod, "get_validator", _get_validator_impl)(file_type)


class ResurrectionService:
    """Phase implementation; session state lives on self.m (via RecoverySession)."""

    def __init__(self, manager: UndeletionManager):
        self.m = manager
        self.session = getattr(manager, "session", manager)

    def enable_ai_repair(self, model_path=REPAIRER_PATH):
        if Path(model_path).exists():
            backend = LocalBackend(str(model_path), n_ctx=REPAIR_N_CTX, n_threads=REPAIR_THREADS)
            self.m.repair_bridge = RepairBridge(backend)
            self.m.resurrection_bridge = ResurrectionBridge(backend)
            logger.info(f"AI repair bridge enabled with model: {model_path}")
            return True
        logger.warning(
            "Repair model not found: %s. GGUF repair disabled; Phase 2 will degrade to "
            "rules-only (Magic Byte / validator). To enable GGUF, set UNDELETE_REPAIRER_PATH "
            "to a local .gguf file (expected: %s, fallback: %s) or pass --rules-only to "
            "suppress this warning and run airgap mode explicitly.",
            model_path,
            REPAIRER_PATH,
            REPAIRER_FALLBACK_PATH,
        )
        return False

    def resurrect_file(
        self,
        file_path: str,
        file_type: str,
        output_dir: str,
        rules_only: bool = False,
        integrity_threshold: float = HEALTHY_THRESHOLD,
        *,
        _lock_held: bool = False,
    ) -> RepairResponse:
        """Resurrect a single corrupted file via rules then optional GGUF."""
        try:
            safe_path = validate_writable_file_path(file_path)
            safe_output = validate_output_path(output_dir)
        except ValueError as e:
            return RepairResponse(success=False, message=str(e))

        # P2-8: take output lock (nested if batch already holds it)
        with optional_output_lock(safe_output, "resurrect_file", _lock_held):
            path = Path(safe_path)
            if not path.exists():
                return RepairResponse(success=False, message=f"File not found: {file_path}")

            data = path.read_bytes()
            validator = get_validator(file_type)
            original_score = validator.validate(data) if validator else 0.0
            attempts: list[str] = []

            # Layer 0: rule repair
            rule_result = apply_rule_repair(file_type, data)
            patched = data
            if rule_result:
                patched, desc = rule_result
                attempts.append(f"rule: {desc}")

            rule_score = validator.validate(patched) if validator else 0.5

            # Layer 1: GGUF (skip if rules_only or no bridge)
            if not rules_only and self.m.resurrection_bridge and rule_score < integrity_threshold:
                region_len = 16
                if file_type in ("jpeg", "png"):
                    region_len = 8 if file_type == "png" else 3
                gguf_result = self.m.resurrection_bridge.resurrect_at_offset(
                    patched,
                    file_type,
                    offset=0,
                    patch_len=region_len,
                    min_score=REPAIR_MIN_SCORE,
                )
                if gguf_result:
                    patched, gguf_score, msg = gguf_result
                    attempts.append(f"gguf: {msg}")
                    rule_score = gguf_score

            final_score = validator.validate(patched) if validator else rule_score
            success = final_score >= integrity_threshold

            resurrected_dir = Path(safe_output) / "resurrected"
            still_broken_dir = Path(safe_output) / "still_broken"
            resurrected_dir.mkdir(parents=True, exist_ok=True)
            still_broken_dir.mkdir(parents=True, exist_ok=True)

            if success:
                out_path = resurrected_dir / path.name
                write_atomic(out_path, patched)
                layers = [a.split(":")[0] for a in attempts] or ["validation"]
                return RepairResponse(
                    success=True,
                    message=(
                        f"Resurrected via {'+'.join(layers)} "
                        f"(score {original_score:.2f} → {final_score:.2f})"
                    ),
                    score=final_score,
                    output_path=str(out_path),
                )

            out_path = still_broken_dir / path.name
            if patched != data:
                write_atomic(out_path, patched)
            return RepairResponse(
                success=False,
                message=(
                    f"Still broken (score {original_score:.2f} → {final_score:.2f}, "
                    f"threshold {integrity_threshold:.2f})"
                ),
                score=final_score,
                output_path=str(out_path) if out_path.exists() else None,
            )

    def resurrect_batch(self, request: ResurrectBatchRequest) -> ResurrectBatchResponse:
        """Run Phase 2 resurrection on corrupted/ (and optionally unrecoverable/)."""
        safe_output = validate_output_path(request.output_dir)
        with holding_output_lock(safe_output, "resurrect"):
            return self._resurrect_batch_unlocked(request, safe_output)

    def _resurrect_batch_unlocked(
        self, request: ResurrectBatchRequest, safe_output: str
    ) -> ResurrectBatchResponse:
        manifest_path = self.m.audit._manifest_path(safe_output)
        if not manifest_path.exists() or request.include_unrecoverable:
            self.m.audit.build_corruption_manifest(safe_output, include_unrecoverable=request.include_unrecoverable)
        manifest = self.m.audit.get_corruption_manifest(safe_output)
        corrupted_dir = Path(safe_output) / "corrupted"
        unrecoverable_dir = Path(safe_output) / "unrecoverable"

        targets: list[Path] = []
        if request.file_paths:
            for fp in request.file_paths:
                p = Path(fp)
                if not p.is_absolute():
                    for candidate_dir in (corrupted_dir, unrecoverable_dir):
                        alt = candidate_dir / p.name
                        if alt.exists():
                            p = alt
                            break
                if p.exists():
                    targets.append(p)
        else:
            for bucket_dir in (corrupted_dir,):
                if bucket_dir.exists():
                    targets.extend([p for p in sorted(bucket_dir.iterdir()) if p.is_file()])
            if request.include_unrecoverable and unrecoverable_dir.exists():
                seen = {p.name for p in targets}
                for p in sorted(unrecoverable_dir.iterdir()):
                    if p.is_file() and p.name not in seen:
                        targets.append(p)

        entry_by_path = {os.path.realpath(e.source_path): e for e in manifest.entries}
        results: list[RepairResponse] = []
        resurrected = 0

        for path in targets:
            entry = entry_by_path.get(os.path.realpath(str(path)))
            file_type = entry.file_type if entry else path.suffix.lstrip(".") or "text"
            result = self.resurrect_file(
                str(path),
                file_type,
                safe_output,
                rules_only=request.rules_only,
                integrity_threshold=request.integrity_threshold,
                _lock_held=True,
            )
            results.append(result)
            if result.success:
                resurrected += 1
            if entry:
                entry.repair_attempts.append(result.message)

        # Refresh manifest with repair attempts
        manifest.entries = list(entry_by_path.values())
        write_text_atomic(self.m.audit._manifest_path(safe_output), manifest.model_dump_json(indent=2))

        attempted = len(targets)
        return ResurrectBatchResponse(
            attempted=attempted,
            resurrected=resurrected,
            still_broken=attempted - resurrected,
            results=results,
        )

    def escalate_repair(
        self,
        file_path: str,
        file_type: str,
        api_key: str,
        model_name: str = "openai/gpt-3.5-turbo",
    ) -> RepairResponse:
        """Phase 3 cloud escalation — only when UNDELETE_API_BOOST=1."""
        if not API_BOOST_ENABLED:
            return RepairResponse(
                success=False,
                message="API boost disabled. Set UNDELETE_API_BOOST=1 to enable escalation.",
            )
        try:
            backend = CloudBackend(api_key, model_name)
            bridge = ResurrectionBridge(backend)
            safe_path = validate_writable_file_path(file_path)
        except (ValueError, ImportError) as e:
            return RepairResponse(success=False, message=str(e))

        path = Path(safe_path)
        data = path.read_bytes()
        result = bridge.resurrect_at_offset(data, file_type, offset=0, patch_len=16)
        if not result:
            return RepairResponse(success=False, message="Cloud escalation produced no valid patch.")

        patched, score, msg = result
        # P1-12: escalate must use same integrity_threshold gate as resurrect_file (0.85)
        # Cloud patch below threshold is still_broken, not resurrected
        parent = path.parent
        if parent.name in ("corrupted", "unrecoverable", "still_broken", "healthy", "resurrected"):
            base_out = parent.parent
        else:
            base_out = parent
        # Decide bucket by score vs threshold (default healthy threshold)
        threshold = HEALTHY_THRESHOLD
        is_success = score is not None and score >= threshold
        bucket = "resurrected" if is_success else "still_broken"
        try:
            out_dir = Path(validate_output_path(str(base_out / bucket)))
        except ValueError:
            out_dir = Path(validate_output_path(str(parent)))
            out_dir = out_dir / bucket
        out_dir.mkdir(parents=True, exist_ok=True)
        suffix = ".escalated" if is_success else ".escalated_broken"
        out_path = out_dir / f"{path.stem}{suffix}{path.suffix}"
        write_atomic(out_path, patched)
        if is_success:
            return RepairResponse(success=True, message=f"escalation: {msg}", score=score, output_path=str(out_path))
        return RepairResponse(
            success=False,
            message=f"escalation still broken (score {score:.2f} < {threshold:.2f}): {msg}",
            score=score,
            output_path=str(out_path),
        )

    def repair_header_for_file(self, file_path: str, file_type: str, output_dir: str | None = None) -> str:
        """Legacy string API — delegates to resurrect_file (rules + optional GGUF)."""
        try:
            safe_path = validate_writable_file_path(file_path)
        except ValueError as e:
            return str(e)

        path = Path(safe_path)
        if not path.exists():
            return f"Error: File not found: {file_path}"

        out_dir = output_dir or str(path.parent)
        rules_only = self.m.resurrection_bridge is None
        result = self.resurrect_file(str(path), file_type, out_dir, rules_only=rules_only)
        if result.success:
            score_str = f"{result.score:.2f}" if result.score is not None else "N/A"
            return f"Successfully repaired header (score: {score_str}). Saved to: {result.output_path}"
        return result.message

