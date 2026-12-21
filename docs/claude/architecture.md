# Architecture

Read this before changing module boundaries, models or anything that touches several modules.

## Modules

`app.py` creates the Flask app and the extensions (`db`, `mail`, `login_manager`, `babel`, `oauth`) and holds the shared helpers and most routes. The other modules do `import app as core` and `from app import app`, then register their own routes and commands on that same `app`. `app.py` imports them near its end (`import mails`, `ai`, `mantis`, `inbound`, `selftests`), after all shared helpers are defined, so the dependency is circular on purpose: import order matters, and a helper used by several modules belongs in `app.py` (or `models.py`), not in a module that imports it.

| Module | Role |
|---|---|
| `models.py` | Models and the `_name()` prefix helper. `LongText` and `Timestamp` pick MariaDB-safe types (64 KB `TEXT`, fractional seconds) |
| `config.py` | `Config` reads `os.environ` once at import. `database_url()`, `table_prefix()` and `engine_options()` are pure functions of the environment so they can be tested |
| `mails.py` | Outgoing mail, ticket subjects, threading, notification texts |
| `inbound.py` | IMAP/Graph polling threads, mail-to-ticket logic, one-off `flask` commands (`import-mail`, `merge-mail-threads`, `tidy-mail-text`, `add-empty-lines`, `set-ticket-language`, `show-staff-answers`, `fetch-mail-attachments`) |
| `ai.py` | AI routes and prompts; providers Ollama and Bedrock (`boto3`); images are sent unless `AI_IMAGES=false` |
| `mantis.py` | Import from MantisBT through its own `MANTIS_DB_*` connection; dry-run preview first |
| `selftests.py` | `/admin/tests` and `/admin/mail-test` |
| `dbtool.py` | Reads the database config for `backup.sh` and `restore.sh` |

The polling thread starts at import of `app.py` (Graph if Azure credentials and mailbox are set, else IMAP). It is skipped for one-off `flask` commands and in the reloader parent. Do not start it from tests.

## Data model in short

`Employee` (flags `is_admin`, `is_manager`, `ai_enabled`, `preferences` JSON), `Contact` (further addresses in `ContactEmail`; the login of the portal), `Project` (`shared_tickets`; contacts sit in projects through `contact_projects`), `Ticket` (public `token`, `status` open, in_progress, resolved, closed, `is_internal`, `locale`, `mantis_id`), `Assignment` (one per ticket), `Message` (`employee_id` null means a contact reply; `is_contact_visible`), `TicketEvent` (audit log, written with `log_event()`), `TicketWatch` (employee or contact, one of the two set), `Attachment`, `InlineImage`, `InboundMail`, `MailDomain`. Fields and relations: `models.py` and the Data Model section of `README.md`.

Texts of messages are stored as HTML from the Quill editor and sanitised with `nh3`. Mail text is cleaned in `inbound.py`.

## Schema changes

There is no migration tool. New tables come from `db.create_all()`; new columns are added by the startup migration list in `app.py` (rows like `('tickets', 'is_internal', 'BOOLEAN NOT NULL DEFAULT FALSE')`; `{projects}` and `{contacts}` stand for prefixed table names) with a type valid on all supported databases. Add the column to the model and to that list, then check a fresh database and an older one (see `database-deploy.md`).

## Language

Locale comes from the session, else the browser. A ticket has its own `locale`; mails to contacts use it, mails to employees use `BABEL_DEFAULT_LOCALE`. Wrap texts in code with `_()` (lazy: `_l()` at module level) and see `i18n-ui.md`.

## Security notes

- A before-request guard refuses cross-site writes by `Origin`/`Referer`; keep new POST routes behind it, and keep `SameSite=Lax` cookies.
- Security headers are set in `set_security_headers`. Assets are served locally from `static/vendor`; do not add CDN links.
- Rate limiting applies to anonymous ticket submission.
