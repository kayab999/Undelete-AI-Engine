# Checkpoint: Undeletion Engine - Release Candidate 1 (RC1)
**Date:** 2026-03-14
**Status:** Stable / RC1

## 🚀 Current Progress
The project has transitioned from a linear prototype to a professional, decoupled, and streaming-capable forensic tool.

### 🏗️ Architecture (Decoupled & Streaming)
- **`UndeletionManager` (Service Layer):** The brain of the system. Handles the orchestration of scanning, clustering, reassembly, and repair.
- **True Streaming Pipeline:** Multi-process engine that `yields` results in real-time, allowing TB-scale processing with minimal RAM footprint.
- **Portability:** All hardcoded paths removed. Config managed via `src/config.py` with environment variable support.

### 🛠️ Core Components
- **Fast Triage:** Optimized Shannon Entropy (Numpy vectorized).
- **AI Classifier:** 1D-CNN trained on real-world JPEG/PNG/TXT fragments (7 classes supported).
- **Semantic Clusterer:** DBSCAN with dynamic `eps` based on embedding variance.
- **Reassembler:** Dual-mode (Beam Search + Evolutionary Genetic Algorithm).
- **AI Repair Bridge:** Secure GGUF integration with Dolphin-Phi-2, hardened against OOM/hallucinations.
- **Validators:** Multi-layer validation (`python-magic` -> `Spec check` -> `PIL/Zipfile parsing`).

### 🖥️ Interfaces
- **CLI Dashboard:** Real-time visual progress using `Rich`.
- **MCP Server:** FastMCP implementation for AI-to-AI interaction.
- **Containerization:** Production-ready `Dockerfile` and `docker-compose.yml`.

---

## 🚦 How to Resume after Restart

### 1. Environment Setup
```bash
cd <project_root>    # e.g., cd ~/undeletion
# Activate the project venv
source .venv/bin/activate
export PYTHONPATH=$PYTHONPATH:$(pwd)
```

### 2. Verify Installation
Ensure `python-magic` and `llama-cpp-python` are available:
```bash
pip install python-magic llama-cpp-python rich torch torchvision
```

### 3. Run a Smoke Test
```bash
# Generate a test disk if needed
python3 scripts/setup_test_env.py

# Run the RC1 CLI
python3 src/main.py data/test_disks/test_disk.img recovered_files/ --genetic
```

### 🐳 Docker Mode
```bash
docker-compose up --build undeletion-cli
```

---

## 📝 Pending for next session
- [ ] Implement `Spatial Locality` in clustering (weighting nearby blocks).
- [ ] Add `python-magic` to the `Dockerfile` (already in the Python logic).
- [ ] Conduct a 1GB stress test to verify the streaming memory stability.
- [ ] Fine-tune the LLM prompts for better ZIP/MP4 header hallucination.
