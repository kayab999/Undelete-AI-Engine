# ADR-001: Frame-Length Prefixing for IPC

**Status:** Accepted (Updated 2026-06-25)  
**Date:** 2026-05-29  
**Deciders:** Systems Engineering  
**Technical Story:** Prevent partial IPC reads from poisoning the main process receiver.

## Context

The pipeline uses `multiprocessing.Queue` for worker↔main communication. Without frame-length validation, a truncated or corrupted payload (from serialization error, SIGKILL mid-write, or memory corruption) would be deserialized directly by the receiver, causing crashes or malformed data propagation.

## Decision

Implement **Frame-Length Prefixing** on all IPC messages:

1. Every message is serialized with **orjson** (see ADR-004). Pickle is prohibited.
2. An 8-byte big-endian unsigned long (`!Q`) header is prepended, containing the exact byte length of the payload.
3. The receiver validates: type check → minimum length → oversize check → truncation check before deserializing.
4. Invalid frames **raise `ValueError`** with a descriptive message at deserialization time.
5. All channels (input, output, status, heartbeat) use `SafeSender`/`SafeReceiver`.

## Consequences

- **Positive:** Blast radius reduced for IPC corruption scenarios. Partial reads are detected and rejected.
- **Negative:** 8 bytes overhead per message; binary block data is base64-encoded in `InputBatch`/`BatchResult`.
- **Positive:** `SafeSender`/`SafeReceiver` are drop-in replacements for raw `Queue.put()`/`Queue.get()`.

## Alternatives Considered

- **pickle:** Rejected — RCE risk (ADR-004).
- **Protocol Buffers:** Rejected — schema evolution complexity for internal IPC.
- **No validation (raw Queue):** Rejected — violates invariant #11 ("No IPC message can poison the receiver").