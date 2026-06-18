# ADR-003: Pydantic-First IPC Contracts

**Status:** Accepted  
**Date:** 2026-05-29  
**Deciders:** Systems Engineering  
**Technical Story:** Prevent schema drift between worker and main process.

## Context

Workers send batch results and status messages to the main process. Without typed contracts, a worker sending a malformed tuple (wrong fields, wrong types) would be silently accepted by the receiver, causing runtime errors downstream. This is "schema drift" — the IPC boundary becomes a point of uncontrolled mutation.

## Decision

All IPC messages are validated against **Pydantic v2 models** at both send and receive boundaries:

### Contracts

| Model | Direction | Fields |
|-------|-----------|--------|
| `BatchResult` | Worker → Main | `results: List[Tuple[int, int, Optional[bytes]]]` |
| `WorkerStatus` | Worker → Main | `level: Literal["FATAL","WARNING","INFO"]`, `message: str`, `worker_pid: int` |

### Enforcement

1. **Worker side:** Wraps results in `BatchResult(results=results).model_dump()` before sending.
2. **Main side:** Validates with `BatchResult.model_validate(raw_data)` before processing.
3. **Invalid messages:** Rejected with a logged warning. Never processed.

## Consequences

- **Positive:** Schema drift caught at runtime, not in production logs.
- **Positive:** Contracts serve as living documentation of the IPC protocol.
- **Positive:** Pydantic's `model_json_schema()` enables automatic TypeScript/type export (future).
- **Negative:** Small serialization overhead (~50μs per message). Negligible vs. 512-byte block I/O.
- **Positive:** CI can validate schemas compile and have correct structure (see `pydantic-export` job).

## Alternatives Considered

- **TypedDict:** Rejected — no runtime validation, only static analysis.
- **Dataclasses:** Rejected — no built-in serialization or validation.
- **Protocol Buffers:** Rejected — adds external dependency, heavier toolchain.
- **No contracts (raw tuples):** Rejected — violates invariant #6 ("All architecture boundaries must be strictly typed").
