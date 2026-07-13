"""Route recovered files into healthy, corrupted, or unrecoverable buckets."""

from __future__ import annotations

from enum import Enum

from src.config import HEALTHY_THRESHOLD, CORRUPT_THRESHOLD


class TriageBucket(str, Enum):
    HEALTHY = "healthy"
    CORRUPTED = "corrupted"
    UNRECOVERABLE = "unrecoverable"


class TriageRouter:
    """Classify integrity scores into triage buckets."""

    def __init__(
        self,
        healthy_threshold: float = HEALTHY_THRESHOLD,
        corrupt_threshold: float = CORRUPT_THRESHOLD,
    ):
        self.healthy_threshold = healthy_threshold
        self.corrupt_threshold = corrupt_threshold

    def classify(self, integrity: float) -> TriageBucket:
        if integrity >= self.healthy_threshold:
            return TriageBucket.HEALTHY
        if integrity >= self.corrupt_threshold:
            return TriageBucket.CORRUPTED
        return TriageBucket.UNRECOVERABLE

    def bucket_dir(self, bucket: TriageBucket) -> str:
        return bucket.value