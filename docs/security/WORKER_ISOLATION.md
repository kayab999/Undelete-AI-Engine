# Worker isolation — design reference (plan task 1.7)

**Status:** Caps implemented; `bwrap` isolation design only

**Date:** 2026-12-05
**Related:** [`THREAT_MODEL.md`](THREAT_MODEL.md), `src/utils/pipeline.py`,
`src/utils/validators.py`, `packaging/`

## 1. Problem

Workers parse adversary-controlled bytes with Pillow, libmagic, validators, and
optionally llama.cpp. Today they run as ordinary child processes. `RLIMIT_AS` and
`RLIMIT_CPU` bound resources but do not stop a parser bug from:

- opening a socket and sending evidence or a beacon;
- reading files outside the selected image and engine data;
- writing outside the output/scratch directory;
- escaping through a symlink or a child process.

This is the highest residual risk in the threat model. It matters more than raising
the coverage number.

## 2. Constraint that rules out the naive design

`ProcessingPipeline` uses `multiprocessing.Process` plus `mp.Queue` (pipes,
semaphores, inherited file descriptors). Wrapping each worker in `bwrap` would require
preserving those descriptors across the sandbox boundary and re-implementing worker
startup. That is fragile and would couple the sandbox to CPython internals.

**Option A therefore sandboxes the whole engine process.** Workers and their children
inherit the mount, PID, and network namespaces. If the engine cannot open a socket or
write outside the run directory, neither can a worker.

## 3. Option A — `bwrap` around the engine

### 3.1 Launcher

Add `src/utils/sandbox_launcher.py` with a small argv builder:

```text
bwrap
  --die-with-parent
  --new-session
  --unshare-pid
  --unshare-net                  # only when cloud escalation is disabled
  --cap-drop ALL
  --proc /proc --dev /dev --tmpfs /tmp
  --ro-bind /usr /usr
  --ro-bind /lib /lib
  --ro-bind /lib64 /lib64
  --ro-bind /etc/ld.so.cache /etc/ld.so.cache
  --ro-bind /etc/fonts /etc/fonts
  --ro-bind <venv-or-appimage> <venv-or-appimage>
  --ro-bind <image> <image>
  --bind <output> <output>
  --setenv PYTHONPATH <engine>
  <python> -m src.cli <command...>
```

Rules:

- The image is mounted read-only; only the validated output directory is writable.
- `--tmpfs /tmp` prevents writes to shared `/tmp`; the engine's per-run scratch must
  live under the output directory (task 1.2).
- `--unshare-net` is the default. If `UNDELETE_API_BOOST=1`, network is required and
  the launcher must log a prominent warning; release mode requires an explicit
  `UNDELETE_ALLOW_NETWORK=1`.
- A fallback `--ro-bind / /` is allowed in development only, never in release.
- If `bwrap` is missing: **fail closed when `UNDELETE_RELEASE=1`**, warn and run
  unsandboxed in development. Do not silently degrade.

### 3.2 Integration points

- `undeletion-ai sandbox -- <command>` (new command) for CLI testing.
- `UNDELETE_SANDBOX=1` makes the GUI/CLI launch itself through the builder.
- AppImage: document that `bwrap` must be present on the host or bundled as a static
  binary; do not assume it.
- Docker already has namespaces; this design is for the desktop/AppImage path.

### 3.3 Why not per-worker `bwrap`

It would be stronger (each worker sees only its own scratch) but requires:
- passing queue FDs through `bwrap` (`--sync-fd` and careful inheritance);
- reworking `_spawn_worker` and heartbeat/status channels;
- proving that spawn, fork, and arena reset still work on every Python version.

That is a later refinement, not the first release gate.

## 4. Decompression and resource caps (independent of A)

These landed first because they are small and reduce the blast radius even without
namespaces. **All rows below are implemented** (2026-12-05), tested in
`tests/test_resource_caps.py`:

| Surface | Control |
|---|---|
| Pillow | `Image.MAX_IMAGE_PIXELS` is set from `UNDELETE_MAX_IMAGE_PIXELS` (default 64M). Dimensions are checked from the header before decode; `DecompressionBombError` and over-limit sizes are validation failures (score 0.0). |
| ZIP/DOCX | Before extraction, `_zip_within_limits()` sums `info.file_size` and rejects above `UNDELETE_MAX_ZIP_UNCOMPRESSED_MB` (default 4096), above `UNDELETE_MAX_ZIP_RATIO` (default 200), above `UNDELETE_MAX_ZIP_ENTRIES`, or with encrypted entries. `_zip_entries_within_limits()` then reads entries in 1 MiB chunks with the same byte cap, so a lying header cannot expand past it. |
| Worker process | `RLIMIT_CORE=0`, `RLIMIT_NOFILE` (`UNDELETE_WORKER_NOFILE`, default 256), `RLIMIT_NPROC` (`UNDELETE_WORKER_NPROC`, default 4096) in addition to `RLIMIT_AS`/`RLIMIT_CPU`. Soft and hard limits are both set; failures are logged, not fatal. |
| IPC | Frame-length cap kept; a boundary test asserts exactly `max_size` is accepted and one byte more is rejected. |
| libmagic | `UNDELETE_MAGIC_PROBE_BYTES` (default 1 MiB) bounds the buffer passed to `python-magic`. |

## 5. Acceptance tests

Caps (implemented in `tests/test_resource_caps.py`):

1. A PNG with absurd dimensions is rejected without decoding pixels.
2. The image pixel cap is configurable and a normal PNG still scores.
3. ZIP declared-size, ratio, entry-count, and encrypted-entry bombs are rejected
   before extraction, and a lying header is stopped by the actual-read cap; a
   normal ZIP and DOCX still validate.
4. libmagic receives at most the configured probe size.
5. Worker RLIMITs are applied as soft+hard values, clamped to the host hard limit,
   and a refused limit is logged without aborting.
6. IPC accepts exactly `max_size` and rejects one byte more.

Isolation (pending, to be added in `tests/test_worker_isolation.py`):

7. If `bwrap` is available, launch a child through the builder and assert it cannot
   connect to `1.1.1.1:80`.
8. The same child cannot create a file outside the declared output directory.
9. A symlink inside the output that points outside is not followed for writes.
10. `UNDELETE_RELEASE=1` with `bwrap` absent exits non-zero.
11. `UNDELETE_API_BOOST=0` produces `--unshare-net`; `=1` requires the explicit
    network override.
12. Existing pipeline tests (arena reset, heartbeat, `ScanIncompleteError`) still pass
    under the sandbox.

Tests that need `bwrap` are skipped with a clear reason when it is unavailable; the
fail-closed release test runs everywhere.

## 6. Rollout order

1. **Done:** caps: Pillow, ZIP, RLIMITs, libmagic, IPC boundary test.
2. Launcher + `sandbox` command + unit tests for argv construction.
3. Integration tests on Linux with `bwrap`; document distro bind requirements.
4. Wire `UNDELETE_SANDBOX` into the CLI and AppImage launcher.
5. Re-evaluate Option B (Landlock + seccomp inside each worker) if `bwrap` proves
   unreliable or if per-worker granularity is required.

## 7. Open questions

- Can the AppImage bundle a static `bwrap` without conflicting with host sandboxes?
- Does the GUI launcher need a separate sandbox profile for model files?
- How should cloud escalation be presented when `--unshare-net` is active?
- Do we need `--unshare-user` for rootless operation on older kernels?
