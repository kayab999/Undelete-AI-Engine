# Tag Checklist — `v0.1.0-rc2`

**Purpose:** Create the annotated git tag as a **conscious last act**, not as a side-effect of the release commit.  
**Do not** auto-push. Prefer a clean host after `scripts/verify_release.py`.

**Tag target:** the commit that is **release-ready on a clean tree after the final gate** (may be the main release commit or a tiny docs follow-up that only fixes audit/release-readiness text). Confirm:

```bash
git rev-parse HEAD
git status --porcelain   # must be empty
python3 scripts/verify_release.py   # 19/19 PASS
```

Do **not** tag an intermediate dirty tree.

Related:

- Commit message: [`COMMIT_MESSAGE_v0.1.0-rc2.txt`](COMMIT_MESSAGE_v0.1.0-rc2.txt)
- Tag message: [`TAG_MESSAGE_v0.1.0-rc2.txt`](TAG_MESSAGE_v0.1.0-rc2.txt)
- Release notes: [`RELEASE_NOTES_v0.1.0-rc2.md`](RELEASE_NOTES_v0.1.0-rc2.md)
- Deploy: [`DEPLOY_CHECKLIST.md`](DEPLOY_CHECKLIST.md)
- Limits: [`KNOWN_LIMITATIONS.md`](KNOWN_LIMITATIONS.md)

---

## Pre-commit

- [ ] `src/version.py` → `__version__ == "0.1.0-rc2"`
- [ ] `python3 scripts/verify_release.py` → **19/19 PASS**
- [ ] pytest: **183 passed** (or current full suite green)
- [ ] ruff clean (`ruff check src/ tests/`)
- [ ] bandit medium+ clean (`bandit -c bandit.yaml -r src/ -ll`)
- [ ] MCP fail-closed under `UNDELETE_RELEASE=1` verified
- [ ] SBOM present: `sbom/cyclonedx.json`, `sbom/spdx.json`
- [ ] SBOM regenerable: `python3 scripts/generate_sbom.py`
- [ ] Release notes with **allowed** and **prohibited** claims
- [ ] Deploy checklist present
- [ ] Known limitations present
- [ ] `CHECKPOINT_RC2.md` present
- [ ] README / ROADMAP / TECHNICAL_AUDIT / BENCHMARK_PROTOCOL updated
- [ ] `pip-audit` workflow present
- [ ] `packaging/build_release.sh` present / versioned for RC2
- [ ] No tokens, secrets, local PhotoRec paths, or user artefacts
- [ ] `git status` shows only expected release / product files (no `photorec.log`, no `.tools/`)

---

## Pre-tag (clean host)

```bash
# 1. Clean working tree
git status --porcelain
git diff --check

# 2. main up to date
git checkout main
git pull --ff-only   # if remote is the authority

# 3. Env
export PYTHONPATH=$(pwd)
export QT_QPA_PLATFORM=offscreen

# 4. Full release gate
python3 scripts/verify_release.py

# 5. Version
python3 -c "from src.version import __version__; print(__version__)"
# expect: 0.1.0-rc2

# 6. No hardcoded secrets (examples in docs are OK; no real tokens)
grep -R "UNDELETE_MCP_TOKEN=" .github docs packaging scripts || true

# 7. SBOM regen — no unexpected drift
python3 scripts/generate_sbom.py
git status --porcelain sbom/
```

**Expected:**

```text
verify_release.py: 19/19 PASS
version: 0.1.0-rc2
pytest: 183 passed (inside verify)
ruff: clean
bandit: medium+ clean
SBOM: present / reproducible
git status: clean (or only intentional post-regen noise reviewed)
```

---

## Create annotated tag (manual)

```bash
# From repo root, on the release commit:
git tag -a v0.1.0-rc2 -F docs/release/TAG_MESSAGE_v0.1.0-rc2.txt

# If you use GPG signing:
# git tag -s v0.1.0-rc2 -F docs/release/TAG_MESSAGE_v0.1.0-rc2.txt

# Verify
git tag -n99 v0.1.0-rc2
git show v0.1.0-rc2 --no-patch
git rev-parse v0.1.0-rc2^{commit}
```

- [ ] Annotated tag created
- [ ] Tag message reviewed
- [ ] Tag points at intended release commit

---

## Push (only after local verification)

Prefer explicit:

```bash
git push origin main
git push origin v0.1.0-rc2
```

Avoid surprising `--tags` of unrelated local tags.

- [ ] `main` pushed
- [ ] tag `v0.1.0-rc2` pushed
- [ ] Release announcement uses **allowed claims only**
- [ ] Optional: packaging artifact from `packaging/build_release.sh` (not required for tag)

---

## Discipline reminder

```text
clean host
verify_release 19/19
no secrets
no local artefacts
SBOM reproducible
tag is a conscious last act
```
