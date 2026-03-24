# GitHub Release Guide

## 1) Preflight

- Confirm no secrets are committed:
  - `.env`
  - provider keys/tokens
  - private logs or DB snapshots
- Rotate any exposed secrets before publishing.

## 2) Optional history cleanup

If a secret was committed before:

- use `git filter-repo` or BFG to rewrite history,
- force-push cleaned history,
- rotate credentials regardless.

## 3) Initial publish

```bash
git init
git add .
git commit -m "chore: initial public release"
git branch -M main
git remote add origin <github-repo-url>
git push -u origin main
```

## 4) Verify CI

- Confirm `.github/workflows/ci.yml` is green:
  - unit tests
  - basic lint
  - docker build smoke

## 5) Tag release

```bash
git tag v0.1.0
git push origin v0.1.0
```
