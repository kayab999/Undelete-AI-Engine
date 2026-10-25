# GA Readiness Audit — Undeletion

**Status:** Active — terminal authority for the current release gate (`v1.1.0-rc1`); the `v1.0.0` terminal state is frozen below.  
**Created:** 2026-08-27 · **Retargeted:** 2026-10-24  
**Supersedes:** For GA-blocking decisions, this document is the single source of truth.  
Earlier audits are frozen-historical and imported into the ledger:
- `reports/audits/ARCHITECTURE_AUDIT_RC2.md` (architecture findings)
- `reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md` (functional/packaging findings)
- `reports/audits/UNDELETION_AUDIT_RESULTS.md` (initial technical audit)

**Machine-verifiable companion:** `reports/audits/ga_debt_ledger.toml`  
**Verifier script:** `scripts/audit_ga_readiness.py`

---

## 1. Honest framing (ADR-006 §9 — claim honesty applies to audits)

"Zero technical debt" is not a verifiable state.

What **is** verifiable:

- **Zero unaccounted debt** — every known item is in the ledger with a disposition.
- **Zero regressed closed items** — paid debt stays paid (re-verified on every audit run).
- **Zero open GA-blockers at tag time** — no `must-fix-ga` items remain open.
- **Zero expired leases** — accepted debt has a valid, reviewed expiry.

This artifact enforces exactly that.

---

## 2. GA gate matrix

Each gate is green only when all its probes pass. "Usable" for a forensic tool means a
practitioner can install it, trust its outputs, reproduce its decisions, and get clear
stop behavior.

| Gate | Dimension | Green when |
|------|-----------|------------|
| **G1** | Correctness & evidence | 192+ tests green incl. destructive; all sealed case packs pass protocol; `phase_violation_count=0` |
| **G2** | Product law | Phase 1 GGUF-free proven (IP-2); no silent repair; stop decisions first-class (test-cited) |
| **G3** | Security | bandit 0 medium+; sandbox/fail-closed tests green; RLIMITs verified; pip-audit clean; SBOM current |
| **G4** | Integrity | Atomic manifest/`.fragments` writes; checkpoint resume verified; `ScanIncompleteError` paths tested |
| **G5** | Operability | Cold-machine bootstrap from docs succeeds; **error-path matrix (§5) fully populated with test citations** |
| **G6** | Distribution | Tagged release + artifacts; Docker builds non-root; install docs; version single-source |
| **G7** | Maintainability | Ledger: 0 open `must-fix-ga`, 0 expired leases; layering probe green; shims retired; ruff clean |
| **G8** | Claims | Doc lint clean (banned phrases); every quantitative claim cites a BENCHMARK_PROTOCOL run |

### GA verdict formula

```
GA_READY = all(G1..G8) AND ledger.open(must-fix-ga)==0 AND ledger.expired_leases==0
```

---

## 3. Disposition policy

### `must-fix-ga`

Blocks the tag. No exceptions, no overrides. Changing disposition requires an ADR diff
(forcing a reviewable, versioned decision record).

### `accepted-lease`

Debt is allowed to exist only with an **expiry date and rationale**. Expired lease = CI
failure. Debt is rented, never owned. Renewal requires a rationale diff (forcing the
question "why is this still here?").

### `scheduled`

Item is tracked but not GA-blocking. Will be addressed post-GA or in a documented
follow-up release.

### `closed`

Every closed item's `verify` commands **re-run on every audit invocation, forever**. A
failing re-check reports `REGRESSED` and blocks the gate. This is the mechanism that makes
paid debt durable: once paid, it stays paid, or the build goes red.

### `resolved-pending-verify`

Item has a fix committed but verify commands have not yet confirmed it. The verifier treats
this as open until the commands pass.

---

## 4. Invariant probes (laws made executable)

Laws from DEVELOPMENT_GUIDE.md and ADR-006, each mapped to a probe:

| ID | Law | Probe | Gate | Cadence |
|----|-----|-------|------|---------|
| IP-1 | Forbidden dependency edges (`utils ↛ services` etc.) | `scripts/check_layering.py --forbid-session-bag` | G7 | CI |
| IP-2 | Phase 1 never invokes GGUF | Static scan of recover path + `test_e2e_text_recovery` | G2 | CI |
| IP-3 | No pickle on IPC (orjson+Pydantic only) | AST import/pattern scan | G3 | CI |
| IP-4 | MCP fail-closed | Existing security tests | G3 | CI |
| IP-5 | Path sandboxes hold | Existing security tests | G3 | CI |
| IP-6 | Atomic manifest/fragment writes | Crash-simulation test (kill mid-write, assert no partial state) | G4 | CI |
| IP-7 | Version single-source | `verify_release.py` | G6 | release |
| IP-8 | Claim honesty | Doc lint: banned phrases scan across README/manual/release notes | G8 | CI |
| IP-9 | Ledger invariants | `audit_ga_readiness.py --summary` | G7 | CI |
| IP-10 | Cold bootstrap | Scripted fresh-container install → `verify_release.py` | G5 | release |

### Probe catalog freshness

The probe catalog itself needs review each release. The `probes_last_reviewed` field in the
ledger `[meta]` section tracks this. A stale probes review date (>90 days) is treated as
debt.

---

## 5. Error-path audit matrix

Most technical-debt audits check what the code *does*; usable-app audits must check what the
code *does when things go wrong*. Every cell must cite a test or recorded evidence. **G5 is
green only when every row has a populated, test-cited cell.**

| Failure mode | Expected surface | Partial-state policy | Status | Citation | Asserts | Mutation Verified |
|---|---|---|---|---|---|---|
| Image missing / unreadable | Actionable message, ValueError | none | verified | `tests/test_disk_ops.py::test_invalid_path` | raises ValueError naming unreadable path | audit-only |
| Image outside `UNDELETE_IMAGE_ROOTS` | Sandbox rejection message | none | verified | `tests/test_security.py::TestReadPathValidation::test_blocked_sensitive_path` | raises ValueError naming blocked path | audit-only |
| Output sandbox violation / symlink escape | Rejection | none | verified | `tests/test_security.py::TestSymlinkSecurity::test_symlink_to_forbidden_dir_blocked` | raises ValueError on forbidden target | audit-only |
| Disk below `UNDELETE_MIN_FREE_DISK_MB` | Pre-flight message, abort | none | verified | `tests/test_g5_matrix_rows.py::test_g5_free_disk_below_floor_refuses_scan_and_reassembly` | raises IOError naming output dir on low disk | `mutation_row4.json` |
| CNN weights missing (`models/*.pth`) | Degraded mode flag + fallback | none | verified | `tests/test_manager.py::test_cnn_weights_missing_error_surface` | sets degraded_mode=True and logs warning naming expected model paths | `mutation_row5.json` |
| GGUF + fallback both missing | Actionable routing message naming expected paths and --rules-only flag (GA-008 closed) | none | verified | `tests/test_g5_matrix_rows.py::test_gguf_missing_actionable_routing_message` | returns False and logs warning naming REPAIRER_PATH, REPAIRER_FALLBACK_PATH, UNDELETE_REPAIRER_PATH, and --rules-only | `mutation_row6.json` |
| MCP token unset with `REQUIRE_TOKEN=1` | Fail-closed rejection | none | verified | `tests/test_mcp_resurrect.py::test_mcp_auth_require_token_fail_closed` | returns an unauthorized error string and performs no recovery action | audit-only |
| Worker killed / OOM mid-scan | `ScanIncompleteError` halt | documented | verified | `tests/destructive/test_pipeline_blast_radius.py::test_pipeline_worker_sigkill_blast_radius` | raises ScanIncompleteError on SIGKILL (narrowed contract: worker SIGKILL pipeline halt; post-abort checkpoint integrity is NOT covered by this row; corrupt-checkpoint resume refusal is covered in Row 9) | audit-only |
| Corrupt/interrupted checkpoint | Clean refuse-to-resume | documented | verified | `tests/test_g5_matrix_rows.py::test_g5_corrupt_checkpoint_refuses_resume_cleanly` | raises IOError naming corrupt checkpoint path | `mutation_row9.json` |
| `resurrect` interrupted, re-run | Overwrite-based deterministic re-run | documented | verified | `tests/test_g5_matrix_rows.py::test_g5_resurrect_rerun_is_idempotent_overwrite` | overwrites output path without error | `mutation_row10.json` |
| Prior run's output dir / lock held | Output lock blocking | documented | verified | `tests/test_output_lock.py::test_run_scan_blocked_when_lock_held` | raises BlockingIOError when lock held | audit-only |

### Mutation Verification Policy
- **GA-Protocol Rows (4, 5, 6, 9, 10):** Require automated execution evidence generated via `scripts/mutation_check.py`. Verification records are written to `reports/audits/mutation_evidence/`.
- **Pre-existing Protocol Rows (1, 2, 3, 7, 8, 11):** Designated as `audit-only`. Verified via citation analysis and test node assertion audit.

---

## 6. Sign-off protocol & evidence hygiene

1. Engineer commits all fixes, marks ledger items as `closed` with `verify` commands.
2. Run `python3 scripts/audit_ga_readiness.py` from a clean tree — must print `GA_READY=true`. Partial `--gate`/`--cadence` runs are scoped and quit before claiming GA readiness; dirty-tree runs emit `ga_ready: false`.
3. **Evidence hygiene convention:** `reports/audits/evidence/` is gitignored to avoid uncommitted state noise. Only phase-gate evidence JSON files (`ga_readiness_<timestamp>.json`) are force-added (`git add -f`) and cited by their close/phase-gate commit.
4. The cited evidence JSON records the environment (`interpreter`, `git_head`) and must be produced by the exact tree state specified in `git_head` (its parent SHA).
5. Closing re-verification failures block the tag regardless of who authored the fix.
6. Tag the ledger target release only when the harness verdict is `GA_READY=true` on a clean tree.

---

## 7. What this artifact cannot do

- It prevents **unaccounted and regressed** debt, not unknown-unknowns; bugs it doesn't
  encode won't be caught.
- Probes only cover *encoded* invariants — the probe catalog itself needs review each
  release (tracked via `probes_last_reviewed`).
- The "file debt in the PR that introduces it" rule is policy, not mechanically
  enforceable — expect ~80% compliance and catch the rest at lease-review time.

---

## 8. Authority chain

```
docs/validation/GA_READINESS_AUDIT.md     ← this file (terminal for the current release gate)
  ├── imports: reports/audits/ARCHITECTURE_AUDIT_RC2.md (frozen-historical)
  ├── imports: reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md §§4-6 (frozen-historical)
  └── imports: reports/audits/UNDELETION_AUDIT_RESULTS.md (frozen-historical)
```

After migration into `ga_debt_ledger.toml`, prior audit documents are **read-only
historical records**. New findings go into the ledger; the prior docs do not get updated.

---

## 9. Terminal state (v1.0.0, frozen)

**Verdict:** `GA_READY=true` (leased — GA-007 active, expires 2026-12-31)  
**Gates:** G1–G8 all green  
**Ledger:** 8 closed, 3 open (GA-007 lease, GA-010 lease, GA-011 scheduled)  
**Evidence:** `reports/audits/evidence/ga_readiness_20260829_152616.json` (`ga_ready: true`, `working_tree_clean: true`)  
**Tag:** `v1.0.0`  
**Authority:** This file remains the terminal authority for the v1.0.0 release. The ledger (`ga_debt_ledger.toml`) is the living registry — closed items re-verify in CI forever.

---

## 10. Current candidate (v1.1.0-rc1, unreleased)

**Status:** Preparation only — no tag, no citable GA evidence yet.  
**Version:** `1.1.0-rc1`  
**Validation:** 213 core + 4 destructive tests pass; `verify_release.py --skip-tests` 18/18; G1–G8 probes green on the working tree.  
**Blocking final evidence:** commit the changes (including refreshed benchmark `latest.json` files), re-run the full audit on the clean commit, then attach the emitted evidence JSON.  
**Open items:** GA-007 (no remote), GA-010 (remaining destructive expansion), GA-011 (scheduled), LICENSE deferred by operator.

---

*Generated 2026-08-27. Machine-verified via `scripts/audit_ga_readiness.py`. Terminal state added 2026-08-29 for v1.0.0. Retargeted 2026-10-24 for v1.1.0-rc1, unreleased.*
