# ADR-001: Frame-Length Prefixing for IPC

**Status:** Accepted  
**Date:** 2026-05-29  
**Deciders:** Systems Engineering  
**Technical Story:** Prevent partial IPC reads from poisoning the main process receiver.

## Context

The pipeline uses `multiprocessing.Queue` for worker↔main communication. Without frame-length validation, a truncated or corrupted payload (from serialization error, SIGKILL mid-write, or memory corruption) would be deserialized directly by the receiver, causing `pickle.loads()` to either crash or produce malformed data that propagates through the system.

## Decision

Implement **Frame-Length Prefixing** on all IPC messages:

1. Every message is serialized with `pickle.dumps()` (highest protocol).
2. An 8-byte big-endian unsigned long (`!Q`) header is prepended, containing the exact byte length of the payload.
3. The receiver validates: type check → minimum length → oversize check → truncation check before deserializing.
4. Invalid frames **raise `ValueError`** with a descriptive message at deserialization time. This fail-fast behavior prevents poisoned payloads from reaching Pydantic validation or business logic. Callers (pipeline drain loops, sovereign tests) treat these as hard rejections.

## Consequences

- **Positive:** Blast Radius reduced from ∞ to 0 for IPC corruption scenarios. Partial reads are detected and discarded.
- **Negative:** 8 bytes overhead per message (negligible for 512-byte block data).
- **Positive:** The `SafeSender`/`SafeReceiver` classes are drop-in replacements for raw `Queue.put()`/`Queue.get()`.

## Alternatives Considered

- **Protocol Buffers:** Rejected — adds external dependency, heavier serialization.
- **JSON with length prefix:** Rejected — `pickle` preserves `bytes` objects natively; JSON would require base64 encoding of binary data.
- **No validation (raw Queue):** Rejected — violates invariant #11 ("No IPC message can poison the receiver").
