import os
import sys
from pathlib import Path

# Base directory of the project
BASE_DIR = Path(__file__).resolve().parent.parent

# Model Paths (Priority: Env Var > Relative to project)
MODELS_DIR = Path(os.getenv("UNDELETE_MODELS_DIR", BASE_DIR / "models"))
CLASSIFIER_PATH = MODELS_DIR / "best_classifier.pth"
SEQUENCER_PATH = MODELS_DIR / "best_sequencer.pth"

# Phase 2 GGUF repair model — NOT bundled. Set UNDELETE_REPAIRER_PATH or use --rules-only.
# Defaults live under models/ only if you place files there; missing paths → rules-only / degraded Phase 2.
_DEFAULT_REPAIR_MODELS_DIR = Path(os.getenv("UNDELETE_REPAIR_MODELS_DIR", str(MODELS_DIR)))
REPAIRER_PATH = Path(
    os.getenv(
        "UNDELETE_REPAIRER_PATH",
        str(_DEFAULT_REPAIR_MODELS_DIR / "qwen2.5-coder-3b-instruct-q4_k_m.gguf"),
    )
)
REPAIRER_FALLBACK_PATH = Path(
    os.getenv(
        "UNDELETE_REPAIRER_FALLBACK_PATH",
        str(_DEFAULT_REPAIR_MODELS_DIR / "qwen2.5-coder-1.5b-instruct-q4_k_m.gguf"),
    )
)

# Hardware / Performance
CHUNK_SIZE = int(os.getenv("UNDELETE_CHUNK_SIZE", 1024))
BATCH_SIZE = int(os.getenv("UNDELETE_BATCH_SIZE", 128))
NUM_WORKERS = int(os.getenv("UNDELETE_NUM_WORKERS", max(1, (os.cpu_count() or 2) - 1)))


def gpu_enabled() -> bool:
    """Whether CUDA may be used when available (runtime env, GUI-wired)."""
    raw = os.getenv("UNDELETE_ENABLE_GPU")
    if raw is None or not str(raw).strip():
        return True
    return str(raw).strip().lower() in ("1", "true", "yes", "on")

# Genetic Algorithm Defaults
GA_POPULATION_FACTOR = 2
GA_GENERATION_FACTOR = 3
DEFAULT_SEED = 42

# Triage Heuristics
ENTROPY_THRESHOLD = (0.1, 7.9)
MIN_EPS = float(os.getenv("UNDELETE_MIN_EPS", 0.1))

# Safety Limits
MAX_RECOVERY_SIZE_MB = int(os.getenv("UNDELETE_MAX_RECOVERY_MB", 500))  # Cap total recovered bytes
# Minimum free space required = max(MIN_FREE_DISK_MB, planned work estimate)
MIN_FREE_DISK_MB = int(os.getenv("UNDELETE_MIN_FREE_DISK_MB", "64"))
MAX_FRAGMENTS = int(os.getenv("UNDELETE_MAX_FRAGMENTS", "100"))  # Beam reassembly cap
# Phase-1 fragment store on disk (SF-2) — independent of recovered-file cap
MAX_FRAGMENT_STORE_MB = int(os.getenv("UNDELETE_MAX_FRAGMENT_MB", "2048"))
MAX_FRAGMENT_COUNT = int(os.getenv("UNDELETE_MAX_FRAGMENT_COUNT", "250000"))  # 0 = no count limit
# GUI pause must stay below worker idle timeout (SF-3)
WORKER_IDLE_SEC = int(os.getenv("UNDELETE_WORKER_IDLE_SEC", "30"))
MAX_PAUSE_SEC = int(
    os.getenv(
        "UNDELETE_MAX_PAUSE_SEC",
        str(max(5, WORKER_IDLE_SEC // 2)),
    )
)

# Triage thresholds (Phase 1 → Phase 2 routing)
HEALTHY_THRESHOLD = float(os.getenv("UNDELETE_HEALTHY_THRESHOLD", "0.85"))
CORRUPT_THRESHOLD = float(os.getenv("UNDELETE_CORRUPT_THRESHOLD", "0.30"))

# Resurrection / GGUF tuning
REPAIR_N_CTX = int(os.getenv("UNDELETE_REPAIR_N_CTX", "2048"))
REPAIR_THREADS = int(os.getenv("UNDELETE_REPAIR_THREADS", str(max(1, (os.cpu_count() or 2) // 2))))
REPAIR_MIN_SCORE = float(os.getenv("UNDELETE_REPAIR_MIN_SCORE", "0.30"))

# API escalation (Phase 3 — disabled by default)
API_BOOST_ENABLED = os.getenv("UNDELETE_API_BOOST", "0").strip() in ("1", "true", "yes")


def _resolve_mcp_require_token() -> bool:
    """
    MCP auth policy:
    - Explicit UNDELETE_MCP_REQUIRE_TOKEN always wins.
    - If unset: fail-closed for release (UNDELETE_RELEASE=1) or frozen binaries;
      soft-open only for pure local development.
    """
    raw = os.getenv("UNDELETE_MCP_REQUIRE_TOKEN")
    if raw is not None and str(raw).strip() != "":
        return str(raw).strip().lower() in ("1", "true", "yes")
    if os.getenv("UNDELETE_RELEASE", "").strip().lower() in ("1", "true", "yes"):
        return True
    if getattr(sys, "frozen", False):
        return True
    return False


# MCP: when true, refuse all tools unless UNDELETE_MCP_TOKEN is set and matches
MCP_REQUIRE_TOKEN = _resolve_mcp_require_token()
