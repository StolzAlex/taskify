---
name: release
description: Preflight checks, deploy.sh and smoke test for a Taskify release to production. Only when the user explicitly asks to deploy. Never deploys a feature branch.
---

# Release to production

Deploying changes production. Run this only when the user asks for it, and read `docs/claude/database-deploy.md` first.

1. **Preflight** (stop at the first failure and report it):
   - `git branch --show-current` is `main`; `git status` is clean.
   - `git fetch origin main`; local `main` equals `origin/main` (the pull request is merged, nothing unpushed).
   - Throwaway environment as in `docs/claude/testing.md`; `python -m unittest` is green apart from `('Email', 'SMTP connectivity')`.
   - The admin self-tests (`/admin/tests`, run against the throwaway database) have no failure.
   - Database change in this release? Say so, and ask the user whether `backup.sh` ran on the server first.
   - **Version:** is the number in `VERSION` the one to release? Count it up for a release (patch for fixes, minor for features), commit it on a branch and let the pull request carry it. After the merge, tag the merge commit (`git tag -a vX.Y.Z -m \"...\"`); push the tag only when the user asks.
2. **Confirm** with the user: what is released (`git log` since the last deploy) and that the server is meant to restart. Wait for the answer.
3. **Deploy:** `./deploy.sh`. A hook checks branch, clean tree and sync with `origin/main` again.
4. **Report** the result faithfully: rsync done, service reported `active`, smoke test `GET /login` answered 200. If a step failed or was skipped, say so with the output. Do not retry a failed deploy on your own; offer `journalctl -u taskify` on the server and the restore path in `docs/claude/database-deploy.md`.
