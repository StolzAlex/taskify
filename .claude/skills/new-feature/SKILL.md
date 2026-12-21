---
name: new-feature
description: Start and finish a Taskify feature or change the way CLAUDE.md demands it. Use when the user asks for a new feature, route, page, mail or setting. Gives the branch, plan, test and checklist steps.
---

# New feature in Taskify

Follow `CLAUDE.md`; this is the order of work.

1. **Plan first.** Read the code the change touches and the matching file in `docs/claude/` (`roles-access.md` for anything with tickets, `database-deploy.md` for models). Say what could break and how you will check it. For anything big (schema, many files, deleting a feature) stop and put the plan to the user before changing code.
2. **Branch.** `git branch --show-current` must not be `main`. Otherwise `git checkout -b <short-name>`.
3. **Throwaway environment.** Follow `docs/claude/testing.md`: virtualenv in the scratchpad, temporary `DATABASE_URL` and upload folder. Never the real `instance/` or `uploads/` (a hook blocks this).
4. **Test first.** Write the test for the new behaviour and run it: it must fail for the expected reason. Then implement small until it passes. Tests that already passed are frozen: never change them without the user's explicit agreement (see `CLAUDE.md`). Use *Contact* and *Project*, never customer or group.
5. **Checklist before reporting done:**
   - Route or query with tickets: server-side access check (`_require_ticket_access`, `_contact_may_access`) and a test with two unrelated contacts.
   - New route, command or self-test: renew the snapshot only for the intended change (`UPDATE_SNAPSHOT=1 python -m unittest`) and read the diff.
   - New feature: a check in `selftests.py` next to similar ones.
   - Visible text: run the `i18n` skill.
   - Database change: works on SQLite, MariaDB, PostgreSQL with a table prefix, no Mantis tables touched.
   - UI: colours unchanged, look at it at about 1000 CSS pixels.
6. **Verify.** `python -m unittest` (only `('Email', 'SMTP connectivity')` may fail) plus one real run of the changed function against the throwaway database. Report failures with their output and say what was not checked.
7. **Commit** with a short English imperative subject, no prefix. Push and open the pull request only when the user asks.
