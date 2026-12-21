# Database, Mantis, backup and deploy

Read this before changing models or SQL, touching `mantis.py`, or deploying.

## Database

- Taskify lives in the **same database as MantisBT** on the server, with its own table prefix. Its settings (`TASKIFY_DB_*`, `TASKIFY_TABLE_PREFIX`, or `DATABASE_URL`) are independent of `MANTIS_DB_*`, so a different or local database stays possible. Without any setting the app uses `instance/taskify.db` (SQLite, no prefix).
- Supported: SQLite, MariaDB/MySQL (`pymysql`), PostgreSQL. Everything you write must work on all of them: no dialect-only SQL without a fallback, booleans as `db.true()`/`db.false()` or explicit defaults, `LongText` for long text, `Timestamp` for times.
- Always name tables through `_name()` in `models.py`, and in raw SQL use the prefixed name (`{projects}` placeholders in the migration list). The prefix must differ from `MANTIS_TABLE_PREFIX` (`config.table_prefix` enforces it).
- **Never modify Mantis tables.** `mantis.py` reads them and only writes Taskify tables. Preview (dry-run) before an import and keep it re-runnable ("nothing is imported twice").
- Schema changes: model plus an entry in the startup migration list (`architecture.md`). The old SQL list in the README ("Migrating an existing database") is for very old installs and is not extended.
- Tests use SQLite only; for a change that touches queries or columns, also try a MariaDB with a prefix if one is available, and say if it was not.

## The rename to contacts and projects (December 2026)

`_rename_to_contacts()` in `app.py` runs before `db.create_all()` in `_init_database()`: it renames the tables and columns listed in `_RENAMED_TABLES` and `_RENAMED_COLUMNS` (with the table prefix), `_drop_stale_indexes()` and `_rename_events()` finish it. Each step is repeatable. Columns are renamed with `RENAME COLUMN` (MariaDB 10.5.2, MySQL 8.0). The README section "Contacts and projects (renamed tables)" tells operators what to expect. Do not delete this code while an installation from before may still exist.

How it was tested, and how to test a migration like it: check out the old commit as a worktree (`git worktree add <scratchpad>/old <commit>`), let its code create and fill a database (SQLite file, and a throwaway MariaDB or PostgreSQL started with Docker under a name of your own; stop it afterwards, and leave other containers alone), copy that database, open the copy with the new code, and compare tables, columns, row counts, relations and page responses. Put a dummy `mantis_*` table into the database to see that it stays untouched. Dump the old database so that the run can be repeated.

## Mantis import

Admin page `/admin/mantis-sync`: preview, then import. Roles map from Mantis levels (Viewer/Reporter/Updater to contact, Developer to staff, Project manager to manager). Imported accounts have `mantis_imported`; blocked Mantis accounts are created deactivated and not invited. Old links `/mantis-tickets/<number>` use `Ticket.mantis_id`.

## Backup and restore

`backup.sh` writes a compacted SQLite copy (also of a database server), a hard-link snapshot of `uploads/` and an application archive including `.env`; optionally copies to S3 (`TASKIFY_BACKUP_S3`). `restore.sh` takes a safety snapshot before it overwrites anything. `dbtool.py` reads the database settings for both. Back up before running anything that changes stored data in bulk (`flask` maintenance commands run as preview first and need `--apply`).

## Production

- Host `aws-wt-mantis` (ssh alias), code in `/opt/taskify`, venv `/opt/taskify/.venv`, gunicorn on `127.0.0.1:8000` behind a web server, systemd unit `taskify`, logs with `journalctl -u taskify`. Production AI runs on AWS Bedrock; `deploy.sh` skips the Ollama setup when `AI_PROVIDER=bedrock` is in the server's `.env`.
- `.env` on the server is never overwritten: `deploy.sh` excludes `.env`, `instance/`, `uploads/`, `backups/`, `.git/` and `.claude/` from its rsync.

## Deploy (`./deploy.sh`)

Run it only from an up-to-date `main` after the pull request is merged and `python -m unittest` and a real run of the change have succeeded. It deploys the checked-out working tree, so confirm `git branch --show-current` is `main` and `git status` is clean; never deploy a feature branch.

1. `rsync -az --delete` of the project to `/opt/taskify` (files that are not in the project folder are removed on the server, except the excluded ones).
2. On the server: stale HTML in the root is removed, packages updated, Ollama set up unless Bedrock, gunicorn timeout ensured, service enabled and restarted; it must report `active`.
3. Smoke test: `GET /login` on `127.0.0.1:8000` must answer 200.

Report the result of each step. If the smoke test fails, look at `journalctl -u taskify -n 30` on the server and tell the user before trying anything else. Do not edit the server's `.env` or the systemd unit by hand without asking.
