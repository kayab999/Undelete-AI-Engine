# Publish RC2 + open PR-B

**Local state (verified):**

| Item | Value |
| --- | --- |
| Tag `v0.1.0-rc2` | points at **`fbb7b9c`** (release freeze) |
| `main` tip (local) | includes Phase 0 architecture docs **after** the tag |
| PR-B branch | `arch/phase1-hygiene` @ `fbff095` |
| Remote `origin` | **must be configured** before push |

This repo currently has **no `remote.origin`**. Configure once:

```bash
git remote add origin <YOUR_GITHUB_URL>
# e.g. git remote add origin git@github.com:ORG/undeletion.git
git remote -v
```

---

## 1. Publish RC2

```bash
git checkout main
git push origin main
git push origin v0.1.0-rc2

# Verify remote tag target
git ls-remote --tags origin 'v0.1.0-rc2'
git rev-parse v0.1.0-rc2^{commit}   # must be fbb7b9c…
```

---

## 2. Push PR-B branch

```bash
git checkout arch/phase1-hygiene
git fetch origin
git rebase origin/main   # if main advanced on remote
python3 -m pytest tests/ --ignore=tests/destructive -q
ruff check src/ tests/
git push -u origin arch/phase1-hygiene
```

---

## 3. Open PR (title)

```text
arch: Phase 1 hygiene — move backends out of services and fix validator registry cycle
```

Body: see section below or use `gh pr create`.

```bash
gh pr create --base main --head arch/phase1-hygiene \
  --title "arch: Phase 1 hygiene — move backends out of services and fix validator registry cycle" \
  --body-file docs/release/PR_B_BODY.md
```

---

## 4. After merge only

- Phase 2 design note / ADR-008 (`RecoverySession` + ports)
- Do **not** start Phase 2 code before PR-B merge + CI green

---

## Supersession reminder (public docs)

```text
RC1 audit baseline: 128 passed (historical).
RC2 release verification: 183 tests, verify_release 19/19.
Post-RC2 architecture hygiene (PR-B): 189 tests on branch.
RC2 tag remains on fbb7b9c — not on hygiene commits.
```
