# ADR-009: GA-007 Accepted Lease Through v1.0.0 Tag

- **Status:** Accepted
- **Date:** 2026-08-28
- **Decision maker:** Carlos (operator), communicated out-of-band

## Context

GA-007 ("No distribution channel — no git remote, no release") was seeded as a `P0 accepted-lease` with `lease_expires = 2026-12-31`. The lease rationale stated: "Lab RC distribution via local tags and SBOM; remote push deferred to operator-controlled origin post-GA sign-off."

At the v1.0.0 readiness review, DECISION 2 was presented: close GA-007 before the tag (Option A) or keep it as an accepted lease through the tag (Option B). The operator chose **Option B**.

## Decision

GA-007 remains `accepted-lease` through the v1.0.0 tag. The tag ships with the lease active.

### Rationale

1. The lease requires that a distribution channel *exists* — not that it is fully polished. A remote with main pushed satisfies the lease.
2. The operator owns the remote/release action (cannot be delegated). Deferring it to post-tag keeps the release unblocked.
3. The lease has expiry teeth: `2026-12-31`. If the lease is not closed by expiry, CI will fail by design (the `expired_leases` invariant in the GA readiness formula).

### Expiry teeth

- `GA-007.lease_expires = 2026-12-31`
- The harness computes `expired_leases` by comparing `lease_expires` against the current date.
- When `expired_leases != 0`, the `GA_READY` formula evaluates to `false`.
- This is by design: an expired lease is a gate failure, not a warning.

### Defined close path

GA-007 is closed when the operator:

1. Adds a git remote (`git remote add origin <url>`)
2. Pushes main (`git push -u origin main`)
3. Creates a release (optional, but recommended for SBOM attachment)

The verify command is machine-runnable:

```
git remote get-url origin
```

When this returns a non-empty URL, GA-007 is closeable. The ledger item's `verify` field will be updated to this command at close time.

### GA-007 in KNOWN_LIMITATIONS.md

GA-007 remains listed in `KNOWN_LIMITATIONS.md` under "Active GA readiness leases" throughout the lease window. This satisfies the G8 probe requirement (every accepted-lease ledger item must appear by ID in KNOWN_LIMITATIONS.md).

## Consequences

- The v1.0.0 tag ships with `GA_READY=true (leased)` — technically ready, honestly leased, awaiting an operator action that is not the agent's to perform.
- When the operator closes GA-007, the ledger item flips to `closed` with `verify = "git remote get-url origin"` and the release URLs cited as evidence. The G8 probe and dangling reference check will validate this automatically.
- If the operator does not close GA-007 by 2026-12-31, CI will fail (`expired_leases != 0` → `GA_READY=false`).

## Related

- GA-007 in [`reports/audits/ga_debt_ledger.toml`](../../reports/audits/ga_debt_ledger.toml)
- GA readiness formula in [`docs/validation/GA_READINESS_AUDIT.md`](../validation/GA_READINESS_AUDIT.md) §2
- ADR-007 (Manager phase services) for the architectural context
