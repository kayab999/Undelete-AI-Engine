# GA Readiness Audit — Undeletion v1.0.0

**Status:** Active — terminal authority for `v1.0.0` release gate  
**Created:** 2026-08-27  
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

| Failure mode | Expected surface | Partial-state policy | Probe |
|---|---|---|---|
| Image missing / unreadable | Actionable message, nonzero exit, no traceback | none | test |
| Image outside `UNDELETE_IMAGE_ROOTS` | Sandbox rejection message | none | test |
| Output sandbox violation / symlink escape | Rejection (existing security tests) | none | test |
| Disk below `UNDELETE_MIN_FREE_DISK_MB` | Pre-flight message, abort | none | test |
| CNN weights missing (`models/*.pth`) | Explicit message naming expected paths | none | test |
| GGUF + fallback both missing | Message routing to `--rules-only` guidance (GA-008) | none | test |
| MCP token unset with `REQUIRE_TOKEN=1` | Fail-closed (existing) | none | test |
| Worker killed / OOM mid-scan | `ScanIncompleteError` + checkpoint state intact | documented | destructive test |
| Corrupt/interrupted checkpoint | Resume or explicit refuse-to-resume, never silent partial output | documented | test |
| `resurrect` interrupted, re-run | Idempotent or explicit re-run semantics | documented | test |
| Prior run's output dir / lock held | portalocker behavior made explicit | documented | test |

---

## 6. Sign-off protocol

1. Engineer commits all fixes, marks ledger items as `closed` with `verify` commands.
2. Run `python3 scripts/audit_ga_readiness.py` — must print `GA_READY=true`.
3. The evidence JSON (`reports/audits/evidence/ga_readiness_<date>.json`) is committed
   alongside the tag.
4. Closing re-verification failures block the tag regardless of who authored the fix.
5. Tag `v1.0.0` only when the harness verdict is `GA_READY=true`.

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
docs/validation/GA_READINESS_AUDIT.md     ← this file (terminal for v1.0.0)
  ├── imports: reports/audits/ARCHITECTURE_AUDIT_RC2.md (frozen-historical)
  ├── imports: reports/audits/RC3_AUDIT_AND_OPENCODE_HANDOVER.md §§4-6 (frozen-historical)
  └── imports: reports/audits/UNDELETION_AUDIT_RESULTS.md (frozen-historical)
```

After migration into `ga_debt_ledger.toml`, prior audit documents are **read-only
historical records**. New findings go into the ledger; the prior docs do not get updated.

---

*Generated 2026-08-27. Machine-verified via `scripts/audit_ga_readiness.py`.*
