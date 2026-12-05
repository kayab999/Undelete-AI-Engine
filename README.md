# Undeletion — Evidence-Guided Reconstruction Engine

**Current candidate:** `v1.1.0-rc1` · prior GA `v1.0.0` `8919862` · **Maturity: lab-grade RC** — not enterprise- or forensic-audited. See [Status & claims](docs/STATUS.md) and the [Threat model](docs/security/THREAT_MODEL.md).

Traditional **file carving** recovers what still has enough structure to be identified. When a file is fragmented, partially overwritten, or metadata-damaged, the usual result is a corrupt file—or no result.

**Undeletion addresses that intermediate space.** It is not primarily a recovery tool or a repair tool. It is a **decision pipeline over fragmented evidence**: classify, reassemble, score, and optionally repair—with **explicit, recorded reasons** to reconstruct, fail, or stop. **Local-first.** No cloud required for the default path.

> When file carving reaches its limits, Undeletion continues with recorded reconstruction decisions.

We do **not** position as “a better PhotoRec.” PhotoRec-class tools own locate-and-extract. Undeletion owns the **next stage**: governed reconstruction (and optional resurrection) with a trail. See [ADR-006](docs/ADR-006-product-positioning.md) and [When Carving Ends](docs/philosophy/WHEN_CARVING_ENDS.md).

## The product is the pipeline (Pipeline > Model)

```
classify → cluster → reassemble → triage → repair
```

| Stage | Decision |
|-------|----------|
| **Classify** | What kind of evidence is this block? (heuristic + optional CNN) |
| **Cluster** | Which fragments belong together? |
| **Reassemble** | In what order? (contiguous disk order, or beam/genetic) |
| **Triage** | Healthy, repairable, or stop? → `healthy/` · `corrupted/` · `unrecoverable/` |
| **Repair** | Phase 2 only: apply rules / optional GGUF under validator gates—or leave `still_broken/` |

**Pipeline > Model.** Models are replaceable stages. In five years nobody will remember the GGUF; they will remember whether decisions were governed. Remove the pipeline and there is no product.

We promise **process**, not miracles: not “we always reconstruct,” but “we always decide explicitly and leave a trail.”

**Verbs:** carving **recovers**. Undeletion **reconstructs** (and may **resurrect**)—or **stops** with a reason.

## Install (prebuilt Linux AppImage)

Download `Undeletion-AI-<version>-x86_64.AppImage` from Releases, then:

```bash
chmod +x Undeletion-AI-*-x86_64.AppImage
./Undeletion-AI-*-x86_64.AppImage            # desktop GUI (default)
./Undeletion-AI-*-x86_64.AppImage --help     # CLI — all commands preserved
```

- **Requirements:** x86_64 Linux, glibc ≥ 2.31, an X11/Wayland desktop session with a working OpenGL driver (Mesa/NVIDIA) for Qt, ~4 GB RAM, and free space for the image plus recovery output.
- **Models:** classifier/sequencer `.pth` files are optional; without them the pipeline runs in heuristics-only degraded mode. The GGUF repair model is never bundled.
- **FUSE:** if FUSE is unavailable, append `--appimage-extract-and-run`.
- **Sandbox:** the AppImage sets `UNDELETE_IMAGE_ROOTS=$HOME` by default; override it to restrict which images can be read.
- **User data:** logs go to `$XDG_STATE_HOME/undeletion-ai/logs`; output defaults to `~/undeletion_output` (`UNDELETE_OUTPUT_DIR` overrides).

Build from source: see [packaging/README.md](packaging/README.md).

## Two phases (never mixed silently)

1. **Recover / reconstruct** — scan → classify → cluster → reassemble → triage. No inline generative repair.  
2. **Resurrect** — explicit rules + optional local GGUF → validator gate → `resurrected/` or `still_broken/`.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.lock
pip install -r requirements-dev.lock   # tests / ruff / bandit
export PYTHONPATH=$PYTHONPATH:$(pwd)

# Phase 1
python3 src/cli.py recover data/test_disks/test_disk.img ~/undeletion_output/

# Phase 2 — rules only (airgap)
python3 src/cli.py resurrect ~/undeletion_output/ --rules-only

# Phase 2 — rules + local GGUF
export UNDELETE_REPAIRER_PATH=/path/to/qwen2.5-coder-3b-instruct-q4_k_m.gguf
python3 src/cli.py resurrect ~/undeletion_output/

# Agents / IDE — stdio by default, no token or port
python3 src/cli.py mcp

# HTTP is explicit and requires a Bearer token
export UNDELETE_MCP_TOKEN="$(openssl rand -hex 32)"
python3 src/cli.py mcp --http --host 127.0.0.1 --port 8000
```

## Documentation

| Document | Purpose |
|----------|---------|
| **[HANDOVER.md](HANDOVER.md)** | **Cold-start for any human/AI tool** — audit, git risk, bootstrap, filters |
| **[Status & claims](docs/STATUS.md)** | What is verified, allowed claims, and claims blocked until a gate closes |
| **[Threat model](docs/security/THREAT_MODEL.md)** | STRIDE across image, MCP, local-user, and supply-chain boundaries |
| **[Worker isolation design](docs/security/WORKER_ISOLATION.md)** | Decompression/RLIMIT caps implemented; `bwrap` sandbox pending (task 1.7) |
| **[MCP transport ADR](docs/ADR-010-mcp-transport.md)** | stdio default, HTTP opt-in with Bearer auth |
| **[v1.1.0-rc1 Release Notes](docs/release/RELEASE_NOTES_v1.1.0-rc1.md)** | What changed; **allowed / forbidden claims** |
| [Deploy checklist](docs/release/DEPLOY_CHECKLIST.md) | Release MCP/GUI/sandbox gate |
| [Known limitations](docs/release/KNOWN_LIMITATIONS.md) | Explicit product limits |
| [Value proposition](docs/VALUE_PROPOSITION.md) | Pipeline > Model; process promise; claim discipline |
| [ADR-006 Positioning](docs/ADR-006-product-positioning.md) | Decision pipeline; drift filter for future engineering |
| [When carving ends](docs/philosophy/WHEN_CARVING_ENDS.md) | Handoff vs PhotoRec-class tools |
| [What Undeletion is not](docs/philosophy/WHAT_UNDELETION_IS_NOT.md) | Limits that build trust |
| [Benchmark protocol](docs/validation/BENCHMARK_PROTOCOL.md) | How we measure—before what we claim |
| [Technical audit](docs/validation/TECHNICAL_AUDIT.md) | Bug findings + fixes (code health) |
| [SBOM](sbom/) | CycloneDX / SPDX from lockfiles |
| [User Manual](USER_MANUAL.md) | Operator workflow |
| [Packaging](packaging/README.md) | AppImage build, layout, release steps |
| [Development Guide](DEVELOPMENT_GUIDE.md) | Structure & principles |
| [Roadmap](ROADMAP.md) | Post-GA objectives |
| [Manifesto](MANIFESTO.md) | Collaborator tenets |
| [Architecture ADRs](docs/) | IPC, workers, contracts, security, resurrection |
| [RC1 Checkpoint](CHECKPOINT_RC1.md) | Historical freeze / env table |

## Security model (RC hardening, in progress)

> These are current controls, not an enterprise certification. Known gaps: no OS-level
> worker isolation, no per-file hashes or signed manifest, and token-based stdio MCP.
> See the [Threat model](docs/security/THREAT_MODEL.md) and [Status & claims](docs/STATUS.md).

- **Write sandbox:** Output and checkpoints under safe roots (`validate_output_path`).
- **Read sandbox:** Disk images under `UNDELETE_IMAGE_ROOTS`; sensitive paths blocked.
- **IPC:** orjson + frame-length prefixing — no pickle.
- **MCP:** stdio by default with no token or port. HTTP is opt-in (`mcp --http`) and requires `Authorization: Bearer` backed by `UNDELETE_MCP_TOKEN`; release builds refuse a non-loopback HTTP bind. See [ADR-010](docs/ADR-010-mcp-transport.md).
- **Integrity:** Scans fail loud (`ScanIncompleteError`) on worker death or lost batches.

## Models (optional stages)

| Model | Size | Phase | Required? |
|-------|------|-------|-----------|
| `models/best_classifier.pth` | 4 MB | Reconstruct | Optional (heuristics-only degraded mode) |
| `models/best_sequencer.pth` | 8 MB | Reconstruct | Optional |
| GGUF repair model | ~1–2 GB | Resurrect | Optional (`--rules-only`) |

GGUF is external — not shipped. See [ADR-005](docs/ADR-005-resurrection-architecture.md).

## Tests & reconstruction evidence

```bash
ruff check src/ tests/
bandit -c bandit.yaml -r src/ -ll             # medium+ fails
export QT_QPA_PLATFORM=offscreen              # GUI lifecycle (pytest-qt)
pytest tests/ -q
pytest tests/test_e2e_text_recovery.py -q
pytest tests/test_benchmark_protocol.py -q

# Sealed case packs (protocol: measure before claim — Evidence Sprint v0.2)
python3 scripts/seal_case_pack.py --all
python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case jpeg-noncontig-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case png-header-corrupt-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case zip-truncated-v1 --rules-only
python3 scripts/run_benchmark_protocol.py --case mixed-noise-v1 --rules-only
```

See [Benchmark protocol](docs/validation/BENCHMARK_PROTOCOL.md) and [Evidence Sprint v0.2](docs/validation/BENCHMARK_EVIDENCE_SPRINT_V0.2.md).  
Packs are Undeletion-only unless peer runs are added under the protocol — **no superiority claims without peers**.

---
*Evidence-guided reconstruction. Local-first. Part of the Sovereign Tools Ecosystem.*
