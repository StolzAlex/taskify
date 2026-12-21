# Taskify

Support ticket system: Flask, SQLAlchemy, Jinja2 templates, Bootstrap, no build step. Contacts submit tickets through a web form, a portal or e-mail; staff handle them. Production runs next to MantisBT on `aws-wt-mantis` (nginx + gunicorn + systemd, `/opt/taskify`). `README.md` is the full reference for setup and configuration; the manuals in `docs/manual-*.md` are shown in the app as help pages.

## Rules that always apply

- **Plan carefully and check back before anything big.** Think a change through first: read the code it touches, name what could break and how you will check it. Make small, targeted changes. Do not make massive changes or overhauls on your own initiative (renaming across many files, restructuring modules, rewriting a page, changing the database schema or stored data, replacing a library, deleting features, changes to production or deploy). For those, put the plan to the user first (what, why, risks, how to test and undo it) and wait for the answer; the same when the request is vague or the scope grows while you work. A user's wish for the goal is not yet approval of a large way to reach it.
- **Test first, and tests are frozen.** Before any extension (new feature, route, setting, mail, behaviour) write the test for it, as a new test or a new case in the matching test file, and see it fail for the right reason. Then build the feature until it passes, together with the whole suite. A test that has passed is **off limits**: do not edit, loosen, skip, delete or rename it, and do not change its expected values, fixtures or the snapshot entries that belong to it, unless the user has explicitly agreed to that change in this conversation. If an existing test fails after your change, the code is wrong until the user says otherwise: report it and ask. Adding tests and renewing the snapshot for something new is fine; changing or removing what is already there is not. A bug fix gets a test that reproduces the bug first.
- **Verify every change before reporting it done.** Run the tests and one pass through the changed function; report failures with their output.
- **Never test against the real database or upload folder.** Use a throwaway database and upload directory (see `docs/claude/testing.md`). The app creates tables and writes files on import.
- **New features get a check in the admin self-tests** (`selftests.py`), next to similar ones. Details in `docs/claude/testing.md`.
- **Visible text, every time:** translate in `translations/de` and `translations/en`, compile the `.mo` files (they are committed), and update the manual in both languages (`*.md` and `*.de.md`). Workflow in `docs/claude/i18n-ui.md`.
- **Naming:** *Contact* and *Project* everywhere: UI, manuals, mails, code, database and addresses. They were called customers and groups until December 2026; do not bring those words back into new code. Left on purpose: the rename migration, redirects of old addresses and the old setting names (`app.py`, `config.py`), Bootstrap's `list-group`/`input-group` classes and regex `.group()`.
- **Contacts must never see tickets of other contacts** (messages, attachments, lists, search, counts, mails, links, AI output included). The only exception is a project that has deliberately switched on `shared_tickets`: contacts of that same project may see each other's tickets, nobody else. Any new route, query or mail that touches tickets needs a server-side check and a test with two unrelated contacts (`docs/claude/roles-access.md`).
- **Database changes must work on SQLite, MariaDB and PostgreSQL with a table prefix** and must never touch Mantis tables (`docs/claude/database-deploy.md`).
- **UI colours:** top bar black (`#2b2b2b`), card headers blue. Do not change colours unasked. If something is too prominent, reduce size, spacing or alignment; keep the layout calm and compact. Check it at about 1000 CSS pixels width.
- Never commit `.env`. Treat ticket contents and contact data as private.

## Workflow

- Work on a feature branch and open a pull request; do not commit to `main` directly. Commit subjects are short English imperative sentences without prefix, as in `git log`. Push only when asked.
- Deploy with `./deploy.sh` only from an up-to-date `main`, after the pull request is merged and `python -m unittest` and the admin self-tests pass. `deploy.sh` syncs whatever is checked out, with `rsync --delete`, and restarts the production service, so check `git branch --show-current` and `git status` first, read `docs/claude/database-deploy.md`, and report the result of the smoke test. Never deploy a feature branch.
- `python -m unittest` before every commit. Renew the snapshot only for an intended change (`UPDATE_SNAPSHOT=1 python -m unittest`) and check its diff.

## Layout

| Path | Contains |
|---|---|
| `app.py` | App setup, shared helpers, most routes, startup migrations (`_init_database`), mail polling thread |
| `models.py` | SQLAlchemy models; table names go through `_name()` for the prefix |
| `config.py` | All settings from `.env`; database URL and prefix logic |
| `mails.py` | Outgoing mail and notifications |
| `inbound.py` | Incoming mail (IMAP, Microsoft Graph), `flask` maintenance commands |
| `ai.py` | AI routes, prompts, providers (Ollama, Bedrock) |
| `mantis.py` | Admin import from MantisBT |
| `selftests.py` | Mail test and admin self-tests |
| `tests/` | `python -m unittest`, `snapshot.json` |
| `templates/`, `static/` | Jinja2 pages, local vendor assets (no CDN) |
| `docs/` | In-app manuals (EN and DE) |
| `translations/` | gettext catalogues (de, en) |

The modules import each other as `import app as core`; routes are plain `@app.route`, there are no blueprints.

## Read when needed

| Task | File |
|---|---|
| Module structure, import cycles, ticket model, mail threading | `docs/claude/architecture.md` |
| Roles, who sees which ticket, internal tickets, view-as | `docs/claude/roles-access.md` |
| Writing or running tests, self-tests, snapshot | `docs/claude/testing.md` |
| Database, table prefix, Mantis, backup, deploy, production | `docs/claude/database-deploy.md` |
| Incoming and outgoing mail, loops, translations, UI, manuals | `docs/claude/mail.md`, `docs/claude/i18n-ui.md` |
