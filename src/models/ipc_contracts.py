"""
Pydantic contracts for IPC messages.

Provides typed, validated message schemas for all pipeline communications.
Ensures schema drift is caught at CI time and prevents silent data corruption.

Security: Uses base64 for binary data to maintain JSON serializability with orjson.
"""

import base64
from typing import List, Optional, Tuple
from pydantic import BaseModel, Field, field_validator


class WorkerStatus(BaseModel):
    """Status message from worker to main process."""

    level: str = Field(..., pattern="^(FATAL|WARNING|INFO)$")
    message: str = Field(..., max_length=4096)
    worker_pid: int = Field(..., ge=0)

    @field_validator("level")
    @classmethod
    def validate_level(cls, v):
        allowed = {"FATAL", "WARNING", "INFO"}
        if v not in allowed:
            raise ValueError(f"Level must be one of {allowed}")
        return v


class BlockResult(BaseModel):
    """Single block classification result.

    Binary data is base64-encoded for JSON serialization (orjson compatibility).
    """

    block_index: int = Field(..., ge=0)
    label: int = Field(..., ge=-1, le=6)
    data: Optional[str] = Field(None, description="base64-encoded block data")


class BatchResult(BaseModel):
    """Batch of block results from a worker.

    Results tuple: (block_index, label, base64_data_or_null)
    Data remains base64-encoded for orjson IPC round-trips.
    """

    results: List[Tuple[int, int, Optional[str]]] = Field(..., max_length=10000)

    @field_validator("results", mode="before")
    @classmethod
    def normalize_base64_data(cls, v):
        """Accept base64 strings or raw bytes; always store as base64 strings."""
        normalized = []
        for block_index, label, data in v:
            if data is None:
                normalized.append((block_index, label, None))
            elif isinstance(data, bytes):
                normalized.append((block_index, label, base64.b64encode(data).decode("ascii")))
            elif isinstance(data, str):
                normalized.append((block_index, label, data))
            else:
                raise ValueError("Block data must be base64 string, bytes, or null")
        return normalized


class ScanRequest(BaseModel):
    """Request to start a scan."""

    image_path: str = Field(..., min_length=1)
    output_dir: str = Field(..., min_length=1)
    use_genetic: bool = False


class RepairRequest(BaseModel):
    """Request for AI header repair."""

    file_path: str = Field(..., min_length=1)
    file_type: str = Field(..., pattern="^(jpeg|png|text|zip|docx|mp4)$")


class RepairResponse(BaseModel):
    """Response from AI repair."""

    success: bool
    message: str = Field(..., max_length=4096)
    score: Optional[float] = Field(None, ge=0.0, le=1.0)
    output_path: Optional[str] = None


class InputBatch(BaseModel):
    """Work batch sent from main process to worker via orjson IPC."""

    chunk_id: int = Field(..., ge=0)
    blocks: List[Tuple[int, str]] = Field(default_factory=list, max_length=10000)
    shutdown: bool = False

    @field_validator("blocks", mode="before")
    @classmethod
    def decode_blocks(cls, v):
        if not v:
            return []
        decoded = []
        for block_index, data in v:
            if isinstance(data, str):
                decoded.append((block_index, data))
            elif isinstance(data, bytes):
                decoded.append((block_index, base64.b64encode(data).decode("ascii")))
            else:
                raise ValueError("Block data must be base64 string or bytes")
        return decoded


class PipelineConfig(BaseModel):
    """Configuration for the processing pipeline."""

    num_workers: int = Field(default=1, ge=1, le=8)
    chunk_size: int = Field(default=1024, ge=256, le=65536)
    max_ram_mb_per_worker: int = Field(default=256, ge=64)


# --- Phase 1: Recover + Triage ---


class RecoveredFileEntry(BaseModel):
    """Single recovered file with triage bucket."""

    filename: str
    type: str
    integrity: float = Field(..., ge=0.0, le=1.0)
    bucket: str = Field(..., pattern="^(healthy|corrupted|unrecoverable)$")
    path: str
    source_blocks: Optional[List[int]] = Field(
        default=None,
        description="Physical block indices assembled into this candidate (forensic provenance).",
    )


class RecoverResponse(BaseModel):
    """Structured response from recover/reassembly phase."""

    healthy_count: int = Field(..., ge=0)
    corrupted_count: int = Field(..., ge=0)
    unrecoverable_count: int = Field(..., ge=0)
    output_dir: str
    manifest_path: str
    files: List["RecoveredFileEntry"] = Field(default_factory=list)


# --- Phase 2: Corruption manifest + Resurrect ---


class CorruptRegion(BaseModel):
    """A damaged byte region within a file."""

    offset: int = Field(..., ge=0)
    length: int = Field(..., ge=0)
    region_type: str = Field(..., pattern="^(header|truncated|structure|marker)$")
    description: str = Field(..., max_length=512)


class ManifestEntry(BaseModel):
    """Diagnostics for one corrupted file."""

    source_path: str
    file_type: str
    integrity: float = Field(..., ge=0.0, le=1.0)
    size_bytes: int = Field(..., ge=0)
    corrupt_regions: List[CorruptRegion] = Field(default_factory=list)
    damage_hints: List[str] = Field(default_factory=list)
    repair_attempts: List[str] = Field(default_factory=list)


class CorruptionManifest(BaseModel):
    """corruption_manifest.json schema."""

    version: str = "1"
    output_dir: str
    entries: List[ManifestEntry] = Field(default_factory=list)


class ResurrectBatchRequest(BaseModel):
    """Request to resurrect corrupted files in an output directory."""

    output_dir: str = Field(..., min_length=1)
    integrity_threshold: float = Field(default=0.85, ge=0.0, le=1.0)
    rules_only: bool = False
    include_unrecoverable: bool = False
    file_paths: Optional[List[str]] = None


class ResurrectBatchResponse(BaseModel):
    """Results from batch resurrection."""

    attempted: int = Field(..., ge=0)
    resurrected: int = Field(..., ge=0)
    still_broken: int = Field(..., ge=0)
    results: List[RepairResponse] = Field(default_factory=list)


class FileListingEntry(BaseModel):
    """One file in a recovery output directory."""

    filename: str
    path: str
    bucket: str
    file_type: str = ""
    integrity: float = Field(default=0.0, ge=0.0, le=1.0)


class FileListingResponse(BaseModel):
    """Directory listing with integrity metadata."""

    output_dir: str
    healthy: List[FileListingEntry] = Field(default_factory=list)
    corrupted: List[FileListingEntry] = Field(default_factory=list)
    unrecoverable: List[FileListingEntry] = Field(default_factory=list)
    resurrected: List[FileListingEntry] = Field(default_factory=list)
    still_broken: List[FileListingEntry] = Field(default_factory=list)


class RecoveryReport(BaseModel):
    """Forensic audit summary for agent consumption."""

    output_dir: str
    source_image_hash: Optional[str] = None
    healthy_count: int = 0
    corrupted_count: int = 0
    unrecoverable_count: int = 0
    resurrected_count: int = 0
    still_broken_count: int = 0
    manifest_path: str = ""
    audit_path: Optional[str] = None
