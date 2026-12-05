# Deploy Checklist — Undeletion RC

**Audience:** operators packaging, hosting MCP, or shipping a lab install  
**Version:** `v1.1.0-rc1`  
**Related:** [`RELEASE_NOTES_v1.1.0-rc1.md`](RELEASE_NOTES_v1.1.0-rc1.md), [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md)

Use this before any **non-dev** deployment. Dev machines may leave MCP soft-open; release must not.

---

## 0. Pre-flight

- [ ] Git tag / version matches intended ship: `v1.1.0-rc1` (`src/version.py`)
- [ ] `requirements.lock` + `requirements-dev.lock` present; install from lock
- [ ] `python3 scripts/verify_release.py` passes on the target class of host
- [ ] `sbom/cyclonedx.json` present for the shipped dependency set
- [ ] Read allowed / forbidden claims in release notes

---

## 1. Security env (release / packaged / MCP HTTP)

| Variable | Required value | Why |
| --- | --- | --- |
| `UNDELETE_RELEASE` | `1` | Release mode; HTTP MCP refuses a non-loopback bind |
| `UNDELETE_MCP_TOKEN` | strong secret | HTTP Bearer token; required only when `--http` is used |
| `UNDELETE_MCP_HOST` | `127.0.0.1` (default) | HTTP bind host; do not expose `0.0.0.0` |
| `UNDELETE_MCP_PORT` | `8000` (default) | Document if changed |

`UNDELETE_MCP_REQUIRE_TOKEN` is legacy: stdio is unauthenticated by design and HTTP
always requires the token.

```bash
export UNDELETE_RELEASE=1
export UNDELETE_MCP_TOKEN="$(openssl rand -hex 32)"
export UNDELETE_MCP_HOST=127.0.0.1
```

- [ ] Token stored outside git / image layers
- [ ] Token rotation plan documented for the site
- [ ] Soft-open warning path not used in production logs as “OK”

**Docker:** image defaults `UNDELETE_MCP_HOST=127.0.0.1`. Still set release token env at runtime.

---

## 2. Sandbox / paths

| Variable | Guidance |
| --- | --- |
| `UNDELETE_IMAGE_ROOTS` | Colon-separated roots allowed for image reads |
| Output directory | Must pass write sandbox (project-relative, `~/undeletion*`, `/tmp`, …) |
| Checkpoint path | Must pass checkpoint validation |

- [ ] Image roots restricted to intended media paths
- [ ] Output dirs on volume with free space ≥ `UNDELETE_MIN_FREE_DISK_MB` (default 64)
- [ ] No shared world-writable output between untrusted tenants

---

## 3. Resource governance (document site defaults)

| Variable | Default | Notes |
| --- | --- | --- |
| `UNDELETE_MAX_FRAGMENTS` | `100` | Beam/cluster cap; truncations should stay auditable |
| `UNDELETE_MAX_FRAGMENT_MB` | `2048` | Phase-1 fragment store size cap |
| `UNDELETE_MAX_FRAGMENT_COUNT` | `250000` | Fragment count cap; `0` disables the cap |
| `UNDELETE_MAX_RECOVERY_MB` | `500` | Recovered payload cap |
| `UNDELETE_WORKER_IDLE_SEC` | `30` | Worker idle timeout |
| `UNDELETE_MAX_PAUSE_SEC` | ~ half of idle | GUI pause auto-resume budget |
| `UNDELETE_NUM_WORKERS` | cpu−1 | Site sizing |

- [ ] Operators know dense junk clusters may hit `MAX_FRAGMENTS` (scale spike soft pressure)
- [ ] Pause budget explained to GUI users (long pause does not kill workers silently)

---

## 4. Cleanup & locks (operator knowledge)

| Behavior | Expectation |
| --- | --- |
| Cleanup | Only `.scratch` / `.tmp` under output — **not** `healthy/` / `corrupted/` / manifests |
| Output lock | `output.lock` with PID + operation metadata; concurrent writers fail loud |
| Atomic writes | Recovered files / manifests / audit via temp + rename |
| Uninstall | Remove venv / package; purge site output dirs intentionally; revoke MCP token |

- [ ] Site runbooks do not instruct “rm -rf output” without confirming evidence retention policy

---

## 5. GUI (if shipped)

- [ ] Tray available: close/minimize dialog behavior documented
- [ ] Tray unavailable: fallback (window close) documented — no silent ghost expectation
- [ ] `QT_QPA_PLATFORM=offscreen` only for CI/tests, not operator desktop
- [ ] Pause auto-resumes by `UNDELETE_MAX_PAUSE_SEC`

---

## 6. MCP smoke (release config)

```bash
export UNDELETE_RELEASE=1
export UNDELETE_MCP_TOKEN=test-token-not-for-prod
# stdio (default): python3 src/cli.py mcp
# HTTP:           python3 src/cli.py mcp --http --host 127.0.0.1 --port 8000
# HTTP without Authorization header → 401
# HTTP with "Authorization: Bearer $UNDELETE_MCP_TOKEN" → allowed under sandbox
```

- [ ] stdio starts with no token and opens no socket
- [ ] HTTP refuses to start without `UNDELETE_MCP_TOKEN`
- [ ] HTTP rejects a missing/wrong Bearer header with 401
- [ ] HTTP accepts the correct Bearer header
- [ ] Bind is localhost unless explicitly overridden **and** justified

---

## 7. CLI smoke

```bash
export PYTHONPATH=$(pwd)
python3 src/cli.py --help
python3 -c "from src.version import __version__; assert __version__ == '1.1.0-rc1'"
# Optional sealed case (lab only):
# python3 scripts/run_benchmark_protocol.py --case txt-header-wipe-contig-v1 --rules-only
```

- [ ] CLI help loads
- [ ] Version string matches the intended RC

---

## 8. Optional components (not bundled)

| Component | Status |
| --- | --- |
| GGUF Phase-2 models | Optional; rules-only is supported |
| PhotoRec peer | Optional local binary for protocol handoff; **not** CI; **not** shipped |
| CUDA torch | Optional; not CI-supported — see `requirements-optional.txt` |

- [ ] Site docs state what is **not** included

---

## 9. Logging & audit artifacts

Expected under recovery output (when pipeline completes):

- triage buckets: `healthy/`, `corrupted/`, `unrecoverable/`, …
- `corruption_manifest.json` (when applicable)
- `recovery_audit.json` / forensic report
- `candidate_rejections.json` (when rejections occur)
- `recover_response.json` (when written)

- [ ] Log location / level (`LOG_LEVEL`) documented for the site
- [ ] Evidence retention policy defined (do not auto-delete triage)

---

## 10. Sign-off

| Role | Name | Date | Result |
| --- | --- | --- | --- |
| Builder | | | pass / fail |
| Security review | | | pass / fail |
| Operator accept | | | pass / fail |

**Ship only if:** security env set, verify_release green, claims match release notes, limitations acknowledged.
