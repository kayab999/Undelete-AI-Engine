import os
from pathlib import Path

# Base directory of the project
BASE_DIR = Path(__file__).resolve().parent.parent

# Model Paths (Priority: Env Var > Relative to project)
MODELS_DIR = Path(os.getenv("UNDELETE_MODELS_DIR", BASE_DIR / "models"))
CLASSIFIER_PATH = MODELS_DIR / "best_classifier.pth"
SEQUENCER_PATH = MODELS_DIR / "best_sequencer.pth"

# Local LLM path (Dolphin-Phi-2)
REPAIRER_PATH = Path(os.getenv("UNDELETE_REPAIRER_PATH", MODELS_DIR / "dolphin-2_6-phi-2.Q4_K_M.gguf"))

# Hardware / Performance
CHUNK_SIZE = int(os.getenv("UNDELETE_CHUNK_SIZE", 1024))
BATCH_SIZE = int(os.getenv("UNDELETE_BATCH_SIZE", 128))
NUM_WORKERS = int(os.getenv("UNDELETE_NUM_WORKERS", max(1, os.cpu_count() - 1)))

# Genetic Algorithm Defaults
GA_POPULATION_FACTOR = 2
GA_GENERATION_FACTOR = 3
DEFAULT_SEED = 42

# Triage Heuristics
ENTROPY_THRESHOLD = (0.1, 7.9)
MIN_EPS = float(os.getenv("UNDELETE_MIN_EPS", 0.1))

# Safety Limits
MAX_RECOVERY_SIZE_MB = int(os.getenv("UNDELETE_MAX_RECOVERY_MB", 500)) # Prevent DoS by disk filling
