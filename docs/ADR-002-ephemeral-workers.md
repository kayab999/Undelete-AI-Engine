# ADR-002: Ephemeral Workers with Arena Reset

**Status:** Accepted  
**Date:** 2026-05-29  
**Deciders:** Systems Engineering  
**Technical Story:** Prevent memory fragmentation in long-running scan sessions (>24h).

## Context

PyTorch models and numpy arrays allocated in worker processes create memory fragmentation over time. Python's garbage collector cannot reclaim memory held by PyTorch CUDA tensors or numpy buffers allocated via `malloc`. After processing millions of blocks, the worker's RSS grows monotonically, eventually triggering OOM kills from the host OS.

## Decision

Workers are **ephemeral** — each worker process exits after `ARENA_RESET_INTERVAL` (10,000) iterations. The main process detects the exit (via heartbeat timeout or natural termination) and spawns a fresh worker with a clean memory state.

### Implementation

1. Worker tracks `iterations` counter. At `max_iterations`, it performs final cleanup (`gc.collect()` + `torch.cuda.empty_cache()`) and exits with code 0.
2. Main process monitors heartbeats via `HeartbeatMonitor`. If a worker's last heartbeat exceeds 15s, it's marked dead.
3. `_respawn_worker()` terminates the old process (if still alive), removes it from the monitor, and spawns a new `mp.Process` with the same worker ID.
4. The new worker loads the model fresh — no stale state carries over.

## Consequences

- **Positive:** Memory usage stays flat regardless of scan duration. RSS of each worker resets to baseline on respawn.
- **Positive:** Process death guarantees CUDA context is freed (OS reclaims GPU memory on process exit).
- **Negative:** Brief throughput dip during respawn (~1-2s for model loading). Mitigated by having `num_workers` parallel — only one worker is respawning at a time.
- **Positive:** Blast Radius = 0 — a dying worker's memory is reclaimed by the OS, not leaked.

## Alternatives Considered

- **In-process `gc.collect()` only:** Rejected — cannot reclaim PyTorch CUDA allocations or fragmented heap. RSS still grows.
- **Pool-based worker reuse:** Rejected — `multiprocessing.Pool` doesn't support clean model reload per worker.
- **Arena allocation with custom allocator:** Rejected — too complex, fragile across PyTorch/numpy versions.
