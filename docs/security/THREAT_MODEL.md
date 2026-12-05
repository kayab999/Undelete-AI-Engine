# Threat Model — Undeletion

**Status:** Draft v0.1 (plan task 0.8)  
**Date:** 2026-12-05  
**Scope:** Linux x86_64 desktop/CLI build, local-first operation, optional MCP server.  
**Out of scope:** multi-tenant hosting, hostile local root, hardware side channels.

**Related design:** [`WORKER_ISOLATION.md`](WORKER_ISOLATION.md) — option A (`bwrap`
around the engine) and the decompression/resource caps for task 1.7.

This document exists because the security controls in the code were chosen before the
threat boundaries were written down. It is the basis for prioritizing the remediation
plan; every control below maps to a task ID from the audit workplan.

---

## 1. Assets

| Asset | Why it matters |
|---|---|
| **Evidence integrity** | Recovered files and the reconstruction manifest must be traceable to the source image. |
| **Host filesystem** | A parser bug or path-traversal bug must not read/write outside the selected scope. |
| **Source image** | Must never be modified; all reads are read-only. |
| **Recovered data (PII)** | Carved files can contain personal or sensitive data. |
| **MCP token / credentials** | Must not leak into agent transcripts, logs, or tool output. |
| **Model files** | Weights are optional stages; tampering changes decisions. |
| **Build/release artifacts** | AppImage, SBOM, checksums and attestations must be verifiable. |
| **Availability** | A crafted image must not exhaust host RAM/disk or wedge the UI. |

## 2. Trust boundaries

```
┌────────────────┐     ┌──────────────────────────────┐     ┌─────────────────┐
│ Hostile image  │────▶│ Parser workers (Pillow,      │────▶│ Reconstruction  │
│ (untrusted)    │     │ libmagic, llama.cpp, IPC)    │     │ + triage        │
└────────────────┘     └──────────────────────────────┘     └────────┬────────┘
                                                                     │
┌────────────────┐     ┌──────────────────────────────┐              │
│ MCP agent      │────▶│ MCP transport + tools        │──────────────┤
│ (semi-trusted) │     │ (stdio default; HTTP opt-in) │              │
└────────────────┘     └──────────────────────────────┘              │
                                                                     ▼
┌────────────────┐     ┌──────────────────────────────┐     ┌─────────────────┐
│ Local user     │────▶│ CLI / GUI                    │────▶│ Output + logs   │
│ (trusted-ish)  │     │                              │     │ (PII)           │
└────────────────┘     └──────────────────────────────┘     └─────────────────┘

┌────────────────┐     ┌──────────────────────────────┐
│ Supply chain   │────▶│ deps, Actions, build, release│
│ (untrusted)    │     │                              │
└────────────────┘     └──────────────────────────────┘
```

1. **Hostile image → engine.** The image is the primary adversary-controlled input.
2. **MCP agent → engine.** The agent is not trusted with the host filesystem or token.
3. **Local user → output/logs.** The user is trusted to run the tool, but outputs still
   contain sensitive data and must not be exposed to other local users.
4. **Supply chain → build/release.** Dependencies, CI actions and release assets can be
   compromised or vulnerable.

## 3. Adversaries

| Adversary | Capability |
|---|---|
| Crafted disk image | Controls bytes parsed by Pillow/libmagic/validators; can attempt decompression bombs, malformed headers, huge dimensions. |
| Compromised or curious agent | Can call MCP tools, pass arbitrary paths, read filenames/errors, attempt prompt injection through carved names. |
| Other local user | Can read world-readable outputs/logs or shared `/tmp` directories. |
| Supply-chain attacker | Can compromise a dependency, a GitHub Action, or a release artifact. |
| Accidental operator | Can point output at the wrong directory, retain PII, or publish unsupported claims. |

## 4. STRIDE by boundary

### 4.1 Hostile image → engine

| STRIDE | Threat | Current state | Control / task |
|---|---|---|---|
| Spoofing | Crafted header makes a fragment look like a valid file. | Validator gate + integrity score. | 2.3 property tests; 2.4 false-file rate. |
| Tampering | Malformed container mutates parser state or output. | In-process workers; RLIMITs (AS/CPU/CORE/NOFILE/NPROC); image/ZIP caps. | **1.7** `bwrap` isolation; 1.2 sandbox. |
| Repudiation | No per-file hash ties output to input. | Missing. | **1.1** manifest v2. |
| Information disclosure | Path traversal in carved filenames; logs leak paths. | Partial sanitisation; logs raw. | 1.1/1.8 sanitise + redact. |
| Denial of service | ZIP/PNG bombs, huge dimensions, RAM exhaustion. | Image pixel cap enforced before decode; ZIP declared-size/ratio/entry caps; worker RLIMITs. No OS isolation yet. | **1.7 partial** (caps done, `bwrap` pending); early scale spike. |
| Elevation of privilege | Parser memory-safety bug escapes worker. | No OS isolation. | **1.7** Landlock/seccomp/bwrap. |

### 4.2 MCP agent → engine

| STRIDE | Threat | Current state | Control / task |
|---|---|---|---|
| Spoofing | Stolen/replayed token. | HTTP Bearer, constant-time compare, per-client 429 window. stdio has no token. | **1.3 done** (`BearerAuthMiddleware`). |
| Tampering | Agent passes unexpected paths/args. | `validate_read_path` / `validate_output_path`; MCP input schema. | 1.2 strict allowlist. |
| Repudiation | No audit trail of agent calls. | Only local logs; not a structured MCP audit trail. | 1.3 follow-up. |
| Information disclosure | `str(e)` includes allowed roots; filenames returned raw. | Path-free `_safe_error`; filenames control-escaped and capped. | **1.3 done.** |
| Denial of service | Repeated scan calls; global cache. | Cache lock + TTL; HTTP auth rate limit. | **1.3 done** for MCP; 1.7 for parser DoS. |
| Elevation of privilege | Tool path reaches host files. | Read/write sandboxes. | 1.2/1.3. |

### 4.3 Local user → output/logs

| STRIDE | Threat | Current state | Control / task |
|---|---|---|---|
| Information disclosure | Other local users read recovered files or logs. | Output dirs/files inherit umask; logs in XDG dir. | **1.8** 0700/0600 + redaction. |
| Tampering | Accidental overwrite of evidence. | Output lock + atomic writes for some artifacts. | 1.1 atomic manifest; 1.2 per-run dirs. |
| Repudiation | No retention/deletion record. | None. | **1.8** retention policy + docs. |
| Denial of service | Output fills disk. | `MIN_FREE_DISK_MB` and `MAX_RECOVERY_SIZE_MB`. | Keep; document. |

### 4.4 Supply chain → build/release

| STRIDE | Threat | Current state | Control / task |
|---|---|---|---|
| Spoofing | Typosquatted dependency. | Lockfile. | 0.1 Re-lock; hashes where feasible. |
| Tampering | Compromised Action or artifact. | Actions pinned by tag, not SHA. | **1.4** SHA pins + cosign/SLSA. |
| Repudiation | Unsigned tags/artifacts, no provenance. | No remote tags or releases; local tags unsigned. | **1.4** SSH-signed tags + cosign. |
| Information disclosure | Build logs leak secrets. | Token injected at runtime. | 1.4 CI secret hygiene. |
| Denial of service | Vulnerable dependency blocks release. | pip-audit weekly only. | **0.1** PR gate; Syft/Grype on images. |
| Elevation of privilege | Build host compromise. | Single maintainer, no branch protection. | 1.4 + 2.6 + branch protection. |

## 5. Current controls vs planned

| Control | Today | Target |
|---|---|---|
| Read sandbox | `UNDELETE_IMAGE_ROOTS`; AppImage sets `$HOME`. | Explicit per-session allowlist; no implicit home. (0.5) |
| Write sandbox | Whitelisted roots incl. any `/tmp` subpath. | Engine-owned 0700 run dirs; no arbitrary `/tmp`. (1.2) |
| Worker isolation | RLIMITs + image/ZIP decompression caps. | No network, syscall filtering, scratch-only writes. (1.7 `bwrap`) |
| Forensic manifest | Name/type/score/size. | Per-file SHA-256, config, model hashes, UTC, `--deterministic`. (1.1) |
| MCP transport | **Done:** stdio default; HTTP opt-in with Bearer; `auth_token` deprecated. | Remove `auth_token` in v1.2. |
| MCP errors/names | **Done:** path-free errors; filenames length-capped and escaped. | — |
| Output/log permissions | umask-dependent. | 0700 dirs, 0600 files, redacted logs. (1.8) |
| Dependency gate | Weekly pip-audit. | PR gate + image scanning. (0.1) |
| Release integrity | Optional GPG for zip; no CI. | Signed tags + cosign/SLSA + checksums. (1.4) |

## 6. Residual risks (accepted until closed)

- No OS-level worker isolation yet (**1.7**); decompression and RLIMIT caps are in
  place, but a parser bug still shares the host network and filesystem.
- No per-file hash or signed manifest (**1.1**).
- The deprecated `auth_token` tool argument remains until v1.2; it is ignored.
- `mcp`/`fastmcp` transitively require PyJWT/authlib/cryptography; stdio does not
  remove them (see ADR-010).
- No signed release or remote tag yet (**1.4**).
- Output/log permissions are umask-dependent (**1.8**).

## 7. Non-goals

- Multi-tenant or internet-exposed MCP service.
- Protection against a hostile local root or kernel compromise.
- Hardware side-channel resistance.
- ISO/IEC 27037 certification (mapping is a later task).

## 8. Review and acceptance

- Review after 0.8 and after 1.3; re-review before 1.1/1.2/1.7 implementation.
- Re-review whenever a trust boundary or transport changes.
- Acceptance: every threat above has an owner/task, a test or verification method,
  and a residual-risk entry if not closed.
