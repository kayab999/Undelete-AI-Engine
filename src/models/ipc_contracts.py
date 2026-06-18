"""
Pydantic contracts for IPC messages.

Provides typed, validated message schemas for all pipeline communications.
Ensures schema drift is caught at CI time and prevents silent data corruption.
"""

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
    """Single block classification result."""
    block_index: int = Field(..., ge=0)
    label: int = Field(..., ge=-1, le=6)
    data: Optional[bytes] = None


class BatchResult(BaseModel):
    """Batch of block results from a worker."""
    results: List[Tuple[int, int, Optional[bytes]]] = Field(..., max_length=10000)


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


class PipelineConfig(BaseModel):
    """Configuration for the processing pipeline."""
    num_workers: int = Field(default=1, ge=1, le=8)
    chunk_size: int = Field(default=1024, ge=256, le=65536)
    max_ram_mb_per_worker: int = Field(default=256, ge=64)
