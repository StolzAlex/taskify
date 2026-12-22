# Taskify — Support Ticket System

A lightweight support ticket web app. Contacts submit tickets via a public (or restricted) form and track progress via a private link. Employees manage tickets internally with rich-text messages, file attachments, assignments, status changes, and GitHub integration. Status updates are emailed to the submitter.

---

## Tech Stack

| Layer | Choice |
|---|---|
| Backend | Python 3, Flask, Flask-SQLAlchemy, Flask-Login, Flask-Mail, Flask-Babel, Authlib |
| Database | SQLite (single file, zero config) — or MariaDB/MySQL, also shared with another application via a table prefix; PostgreSQL |
| UI | Bootstrap 5 + Bootstrap Icons, Quill.js rich-text editor (served locally from `static/vendor`) |
| Templates | Jinja2 (server-side, no build step) |
| i18n | gettext/pybabel — English and German included |
| Auth | Password-based (employees + contacts) + GitHub OAuth SSO (employees) |

---

## Installation

```bash
# 1. Clone / download the project
cd taskify

# 2. Create and activate a virtual environment
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Create your local environment file
cp .env.example .env
# then edit .env with your settings
```

---

## Running in Development

```bash
python app.py
```

The server starts on **http://localhost:5000**.

### First-run setup

On a fresh database, visit **http://localhost:5000/setup** to create the first admin account. The setup page is automatically disabled once any employee account exists.

### AI features with AWS Bedrock

The AI buttons (briefing, suggest reply, suggest title) run on a local Ollama model by default, or on any Amazon Bedrock model that supports the Converse API with streaming and system prompts.

1. Make sure the model is available to your account in the chosen region (Bedrock console). Copy its model ID, or the ID of an inference profile if the model requires one.
2. Add to `.env` and restart the app:

```ini
AI_ENABLED=true
AI_PROVIDER=bedrock
BEDROCK_REGION=eu-central-1
BEDROCK_MODEL_ID=eu.anthropic.claude-haiku-5-5
```

**Claude 5.5 in Frankfurt:** use an inference profile such as `eu.anthropic.claude-haiku-5-5` or `eu.anthropic.claude-opus-5-5`; the bare model ID does not work in `eu-central-1`. The EU profile routes requests between regions inside the EU, `global.…` worldwide. Leave `BEDROCK_TEMPERATURE` unset. Optionally, `BEDROCK_EFFORT` (`low` to `max`) controls how much the model reasons; `low` is faster and cheaper. `BEDROCK_MAX_TOKENS` (default 16000) limits reasoning and answer together. Set `AI_TIMEOUT=110`.

3. Give the app credentials. On EC2, attach an IAM role to the instance; alternatively set `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`, or a Bedrock API key in `AWS_BEARER_TOKEN_BEDROCK`. A minimal policy:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "bedrock:InvokeModelWithResponseStream",
    "Resource": [
      "arn:aws:bedrock:*::foundation-model/*",
      "arn:aws:bedrock:*:*:inference-profile/*"
    ]
  }]
}
```

Narrow the resources to the models you actually use.

**Images:** reply suggestions and briefings also send the images embedded in the ticket, so that the model can read screenshots (up to 20, the newest first; small icons and images in folded signatures are left out, large ones are scaled down). Images of internal notes only go into briefings. Screenshots can show names, contact data or passwords; set `AI_IMAGES=false` to send text only, which is also necessary for models without image input. Ollama always gets text only.

If a button reports an error, the details are in the server log (`journalctl -u taskify`). Ticket subjects, descriptions and messages, **including internal notes**, are sent to AWS. An inference profile may process them in other regions than the one configured.

### Email in development

Start a local debug SMTP server in a separate terminal — it prints every outgoing email to the console without delivering it:

```bash
python -m aiosmtpd -n -l localhost:1025
```

This matches the default `MAIL_SERVER=localhost` / `MAIL_PORT=1025` in `.env.example`.

---

## Tests

```bash
python -m unittest
```

The tests use a temporary database, never read `.env` and have no network. They check routes, commands and the main pages, that contacts cannot reach tickets of other contacts through any route, list, counter or mail, and run the admin self-tests with and without AI. After an intended change, renew `tests/snapshot.json` with `UPDATE_SNAPSHOT=1 python -m unittest` and check its diff.

## Configuration

All settings are loaded from a **`.env` file** in the project root (via `python-dotenv`). Copy `.env.example` to `.env` and fill in the values you need. `.env` is gitignored and must never be committed.

| Variable | Default | Description |
|---|---|---|
| `SECRET_KEY` | `dev-secret-…` | Flask session signing key — **change in production** |
| `APP_BASE_URL` | *(empty)* | Public address, e.g. `https://support.example.com`; used for all links in e-mails. **Set it in production** |
| `MAIL_OWN_ADDRESSES` | *(empty)* | Aliases of the support mailbox, comma separated (see [Mail loops](#mail-loops)) |
| `MAIL_SENT_COPY` | `true` | Copy employees' answers into "Sent Items" of `GRAPH_MAILBOX` |
| `NEW_TICKET_NOTIFY` | *(empty)* | Addresses notified about every ticket created with the web form, comma separated; may be the support mailbox (see [Mail loops](#mail-loops)) |
| `SUBMIT_RATE_LIMIT` | `5 per minute;20 per hour` | Anonymous ticket submissions per IP address and Gunicorn worker |
| `PRIVACY_URL` | *(empty)* | Link to your privacy policy (`https://…`), shown in the footer and under the submit form |
| `CONTACT_AUTO_MAILS` | `true` | `false`: contacts get no confirmations and status mails. Answers that employees write for them in Taskify, watcher copies of these and password mails are still sent; employees get everything as before |
| `CONFIRMATION_LIMIT_PER_HOUR` | `5` | Tickets per sender and hour that still get a confirmation |
| `DATABASE_URL` | `sqlite:///taskify.db` | SQLAlchemy DB URI |
| `TASKIFY_DB_TYPE` / `_HOST` / `_PORT` / `_NAME` / `_USER` / `_PASS` | _(none)_ | Taskify's own database settings; ignored if `DATABASE_URL` is set. See the admin manual, *Database* |
| `TASKIFY_SQLITE_PATH` | `taskify.db` | SQLite file used with `TASKIFY_DB_TYPE=sqlite`; relative to `instance/` |
| `TASKIFY_TABLE_PREFIX` | _(none)_ | Prefix of all Taskify tables on a database server, e.g. `taskify_`; SQLite uses none |
| `PUBLIC_TICKETS` | `true` | Set to `false` to require login for ticket submission and status views |
| `MAIL_SERVER` | `localhost` | SMTP host |
| `MAIL_PORT` | `1025` | SMTP port |
| `MAIL_USE_TLS` | `false` | Enable STARTTLS |
| `MAIL_USERNAME` | _(none)_ | SMTP username |
| `MAIL_PASSWORD` | _(none)_ | SMTP password |
| `MAIL_DEFAULT_SENDER` | `noreply@taskify.local` | From address; `Name <address>` is accepted too |
| `MAIL_SENDER_NAME` | _(`APP_NAME`)_ | Sender name shown to recipients; overrides a name in `MAIL_DEFAULT_SENDER`. Mails with an employee's reply show `employee name (name)`; the address stays the same |
| `MAIL_USE_SSL` | `false` | Enable SSL/TLS on connect (port 465). Use instead of `MAIL_USE_TLS` for implicit TLS |
| `MAIL_SUPPRESS_SEND` | `false` | Set to `true` to silently drop all emails (dev mode) |
| `BABEL_DEFAULT_LOCALE` | `en` | Default UI language (`en` or `de`) |
| `GITHUB_CLIENT_ID` | _(none)_ | GitHub OAuth App client ID — enables SSO login button |
| `GITHUB_CLIENT_SECRET` | _(none)_ | GitHub OAuth App client secret |
| `GITHUB_ORG` | _(none)_ | GitHub organisation name — scopes PR/issue search and repo listing |
| `GITHUB_TOKEN` | _(none)_ | GitHub Personal Access Token — enables PR/issue search and issue creation |
| `MANTIS_DB_HOST` | _(none)_ | MantisBT MySQL/MariaDB hostname — pre-fills the sync form |
| `MANTIS_DB_PORT` | `3306` | MantisBT database port |
| `MANTIS_DB_NAME` | `bugtracker` | MantisBT database name |
| `MANTIS_DB_USER` | _(none)_ | MantisBT database username |
| `MANTIS_DB_PASS` | _(none)_ | MantisBT database password |
| `MANTIS_TABLE_PREFIX` | `mantis_` | MantisBT table prefix |

---

## GitHub Integration

Taskify has three independent layers of GitHub integration. Each requires different credentials and can be enabled separately.

### 1 — GitHub OAuth SSO (employee login via GitHub)

Lets employees sign in with their GitHub account instead of a password.

1. Go to **github.com → Settings → Developer settings → OAuth Apps → New OAuth App**.
2. Fill in:

   | Field | Development | Production |
   |---|---|---|
   | Homepage URL | `http://localhost:5000` | `https://yourdomain.com` |
   | Authorization callback URL | `http://localhost:5000/auth/github/callback` | `https://yourdomain.com/auth/github/callback` |

3. Copy **Client ID** and generate a **Client Secret**, then add to `.env`:
   ```dotenv
   GITHUB_CLIENT_ID=your_client_id
   GITHUB_CLIENT_SECRET=your_client_secret
   ```
4. Restart the app — a **Login with GitHub** button appears on the login page.

Admins link employee accounts to GitHub from **`/admin/employees`** by entering the employee's GitHub username. The app resolves it via the GitHub API and stores the numeric user ID. Once linked, that employee can sign in via GitHub without a password.

> Update the callback URL in your GitHub OAuth App settings when you go to production.

---

### 2 — PR / Issue search and GitHub Issue creation

Enables live PR/issue search in the ticket sidebar and one-click GitHub issue creation from a ticket.

**Requires a Personal Access Token (PAT):**

1. Go to **github.com → Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
2. Set **Resource owner** to your organisation (GitHub will request org admin approval).
3. Under **Repository access**, select the repositories to include.
4. Under **Permissions**, grant at minimum:
   - **Issues: Read and write** (enables search + issue creation)
5. Copy the token and add it to `.env`:
   ```dotenv
   GITHUB_TOKEN=github_pat_xxxxxxxx
   ```

**Optionally scope search to your organisation:**

```dotenv
GITHUB_ORG=your-org-name
```

When set:
- The PR/issue search box is scoped to that org automatically.
- The **Create GitHub Issue** sidebar card lists only repos from that org.
- Search supports a `reponame: query` prefix to narrow to a single repo (see below).

> **Fine-grained token and org approval:** If the token is created with an org as resource owner, an org admin must approve it under **Organisation settings → Personal access tokens → Pending requests** before it works.
>
> **Alternative — classic PAT:** A classic token (`ghp_` prefix) with `repo` and `read:org` scopes works without org admin approval but grants broader access.

---

### 3 — Searching PRs and issues from a ticket

On any ticket detail page, the **GitHub Link** sidebar card lets you search and link a PR or issue:

- Type a query to search across all org repos (when `GITHUB_ORG` is set).
- Prefix with `reponame:` to narrow to a specific repo:
  ```
  website: login bug
  ```
  This searches `org/website` for "login bug".
- Clicking a result links it to the ticket, storing the URL and title.
- When a linked **issue** is closed on GitHub, the Taskify ticket is automatically set to **Closed** the next time the ticket detail page is opened.

---

### 4 — Creating a GitHub Issue from a ticket

The **Create GitHub Issue** card in the ticket sidebar (visible when `GITHUB_TOKEN` and `GITHUB_ORG` are configured) lets you:

1. Expand the card — repos are loaded from the org via the GitHub API.
2. Select a repository from the dropdown.
3. Click **Create Issue** — GitHub creates the issue with:
   - **Title**: ticket subject
   - **Body**: ticket description + submitter email + Taskify ticket reference
   - **Labels**: `enhancement`, `patch` (created in the repo if missing)
   - **Assignee**: the ticket's assigned employee's GitHub login (if linked)
4. The new issue is automatically linked back to the ticket.

---

## Unsent drafts

Text in the forms for a new ticket, a contact reply and a ticket message is kept in the browser (`localStorage`) until the server has stored it, so it survives a lost connection, an error page, an expired login or a reload. Drafts are separate for each signed-in person and expire after 7 days. Selected files are not kept, and edits of existing messages are not covered.

## Incoming mail

A mail stays unread until it has been stored as a ticket or reply. A failing mail is retried at every poll; after 24 hours (and at least 5 attempts) it is marked read and **flagged** in the mailbox. Mark it unread to try again. With Microsoft Graph the app registration needs the application permission **Mail.ReadWrite**. With Microsoft Graph and IMAP, images within the text and attached files are imported (up to 16 MB each; attached mails and cloud links are left out). In an IMAP mail whose plain text part does not mark the place of an image, the image becomes an attachment. For tickets imported without their files: `flask --app app fetch-mail-attachments --since 2026-11-01` (preview; `--apply` to fetch). Run `merge-mail-threads` before it.

### Which mails are fetched

By default only **unread** mails are fetched: whatever somebody has already opened in the mailbox is missed. With Microsoft Graph:

| Variable | Default | Effect |
|---|---|---|
| `GRAPH_SYNC_SINCE` | *(empty)* | `YYYY-MM-DD`: each poll also takes read mails from this date on. Mails older than 24 hours are imported without any notification |
| `GRAPH_SYNC_LOOKBACK_DAYS` | `7` | A poll looks back no further than this; after a longer outage use `import-mail` |
| `INBOUND_CONTACTS_ONLY` | `false` | Only active contact accounts open new tickets (IMAP too). Replies to a sender's own ticket are still accepted. Other mails stay untouched in the mailbox |

**Allowed domains:** under **Admin → Mail Domains** an admin can list domains such as `@example.com`. With `INBOUND_CONTACTS_ONLY=true`, their senders may open tickets without a contact account (exact domain, no subdomains; deactivated contacts stay blocked). The list also applies to `import-mail`.

All folders are searched except junk, deleted items and drafts. Mails of one Outlook conversation go into one ticket if they come from the submitter, from a colleague with the same domain, or from an active employee. A mail of an employee is visible to the contact if the submitter is in To or Cc and Exchange marks it as internally authenticated, else it is an internal note (always with IMAP). `flask --app app show-staff-answers --since 2026-11-01` (preview; `--apply` to change) corrects answers stored as notes earlier; nobody is mailed. If an employee starts a thread by writing to an outsider with the support mailbox in copy, the outsider (the first in To, else in Cc; not the sender's domain, not our own) becomes the submitter, the mail an answer visible to them, and nobody gets a confirmation; the project's responsible employees are told as usual. This needs Microsoft Graph and a mail Exchange marks as internally authenticated. With `INBOUND_CONTACTS_ONLY=true` the outsider must be a contact or from a listed domain, else the mail stays in the mailbox. The same applies to a new mail to an outsider written with the mailbox address itself; as for other sent answers this needs `GRAPH_SYNC_SINCE` or `import-mail`, and it includes every such mail that belongs to no ticket, also forwards and mails to suppliers. With IMAP the employee is the submitter, and an answer of the outsider yields a second ticket. `flask --app app merge-mail-threads` (preview; `--apply` to merge) repairs tickets that were split earlier and that nobody has worked on. Answers sent with the mailbox address (found in "Sent Items", or as a copy Exchange marks as internally authenticated) are added to the ticket of their conversation, visible to the contact if the submitter received them; this needs `GRAPH_SYNC_SINCE` or `import-mail`. Mails sent from other mailboxes are only seen if the support mailbox receives a copy.

To import past mails once (no mail is sent, the mailbox is not changed, tickets keep the mail's date):

```bash
flask --app app import-mail --since 2026-11-01            # preview, also lists skipped senders
flask --app app import-mail --since 2026-11-01 --apply
```

Create missing contacts from the list of skipped senders, then run it again; nothing is imported twice.

Runs of empty lines are reduced to one, and Outlook's `<tel:…>` / `<mailto:…>` suffixes are removed. Quoted earlier mails are indented and collapsed in the view (in the ticket text they start open); a mail forwarded without comment and answers written between `>` lines stay as they are. The AI still reads everything. Long signatures (six lines or more after the closing and name, or after a `--` / `_____` rule) are shown collapsed; the stored text is not changed. For entries imported earlier: `flask --app app tidy-mail-text` (preview; `--apply` to change).

Texts are shown as typed in the editor: no gap between lines, empty lines as written. Entries imported from mail or MantisBT before this was introduced need their empty lines stored once: `flask --app app add-empty-lines` (preview; `--apply` to change). Back up the database first.

Tickets opened by mail or imported from Mantis get the language their text is written in (German or English), else `BABEL_DEFAULT_LOCALE`; the web form stores the language the page was shown in. Employees can change it on the ticket page. For tickets which exist already: `flask --app app set-ticket-language` (preview; `--apply` to change).

All mails are sent as HTML with a plain-text version: to contacts in the language of the ticket, to employees and for password setup in `BABEL_DEFAULT_LOCALE`. The layout is in `templates/mail/layout.html`; images of an answer are attached and named in the text.

Answers of employees that are mailed to the submitter are also put into "Sent Items" of `GRAPH_MAILBOX` (`MAIL_SENT_COPY=false` switches this off). Sending stays with SMTP; the copy needs the application permission `Mail.ReadWrite` only. Confirmations, status mails and internal notifications are not copied.

### Mail loops

- Taskify never mails its own addresses (`MAIL_DEFAULT_SENDER`, `IMAP_USER`, `GRAPH_MAILBOX`, `MAIL_OWN_ADDRESSES`) and ignores mail sent from them.
- The one exception is the notification of `NEW_TICKET_NOTIFY`, which may go to the support mailbox. It opens no ticket and stays unread there. Tickets that arrived by mail are not reported, the original mail is already in the mailbox.
- Outgoing mails carry `Auto-Submitted: auto-generated`.
- Incoming automatic mails are ignored: auto-replies, bounces, bulk mail, anything marked `Auto-Submitted`. This includes monitoring or form systems that mark their mails this way. Ignored mails are marked read and logged.
- A sender with more than `CONFIRMATION_LIMIT_PER_HOUR` tickets within an hour gets no further confirmations.

## Usage

### Login

All users — employees and contacts — log in at **`/login`** using their **email address** and password, or (employees only) via **GitHub OAuth**.

### Public ticket mode

When `PUBLIC_TICKETS=true` (default), anyone can submit a ticket at `/` and track it at `/status/<token>` without logging in.

A logged-in contact can open and answer a ticket only if they submitted it, watch it, or belong to its project and the project shares its tickets (*See all tickets*, off by default).

When `PUBLIC_TICKETS=false`:

- Mails to a submitter without an account carry no status link; they are invited to reply by e-mail if the sender address is read by Taskify.
- `/` and `/status/<token>` require a contact or employee login.
- Unauthenticated visitors are redirected to `/login` (the status link is preserved as `?next=` so they land back after login).

### For contacts (anonymous)

1. Visit **`/`** — fill in email, subject, and description to open a ticket.
2. A confirmation email is sent with a private link: **`/status/<token>`**.
3. Use that link to track status, read replies from support, and send follow-up messages.
4. Replies are disabled once a ticket is `Resolved` or `Closed`.
5. The public link shows a friendly 410 page for resolved/closed tickets. Only logged-in contact account holders can still view their own closed tickets.

Employee names are never shown to contacts.

### For contacts (with a contact account)

Managers create contact accounts at `/manager/contacts`. The contact receives a welcome email with login credentials.

1. Log in at **`/login`** with your email and password.
2. When submitting a ticket, your email is pre-filled and locked.
3. **My Tickets** dashboard shows all tickets submitted with your email address.
4. Resolved/closed tickets appear as plain text (no active link) in the list.
5. Attachments from employee messages are visible on the `/status/<token>` page.

### For employees

1. Log in at **`/login`** with your email (or via GitHub).
2. The **Dashboard** lists tickets, with a **My Tickets / All Tickets** toggle.
   - Admin and manager accounts default to *All Tickets*.
   - Staff accounts default to *My Tickets* (tickets assigned to them).
   - A **Watched** tab shows only tickets you are subscribed to, each marked with an eye icon.
   - The chosen view is **saved per user** in the database and restored on next login.
   - Filter by status or project using the dropdowns (auto-submit on change). The project dropdown appears automatically when any projects exist.
3. On a ticket detail page you can:
   - **Add a message** using the Quill rich-text editor. Optionally attach a file inline. Check *Visible to contact* to send it as an email reply.
   - **Change status** — triggers an email notification to the submitter and all watchers.
   - **Assign** the ticket to an active employee.
   - **Watch / Unwatch** — subscribe to email notifications for this ticket (status changes, contact replies, new internal messages). The sidebar button toggles your watch. Watched tickets appear in the **Watched** tab on the dashboard and are marked with an eye icon in the ticket table.
   - **Set an internal title** — optional free-text title visible only to employees. When set, it is used as the GitHub issue title instead of the contact-facing subject.
   - **Assign to a project** — select a project from the *Project* sidebar card. Its contacts see the ticket in their **Project Tickets** tab only if the project shares its tickets (*See all tickets*, off by default).
   - **Link a GitHub PR or Issue** — search via the sidebar card; supports `reponame: query` prefix.
   - **Create a GitHub Issue** — select a repo and click Create; the issue is linked automatically. Uses the internal title if set, otherwise falls back to the ticket subject.
   - If the linked GitHub issue is closed, the ticket status is synced to *Closed* on next page load.

### For managers

Managers have access to **`/manager/contacts`**:
- Create contact accounts (sends a welcome email with credentials).
- Assign contacts to one or more **Projects** (multi-select; type a new name to create inline).
- Edit a contact's name, email, project assignments, or password (pencil button).
- Activate/deactivate or delete contact accounts.

### For admins

Admins have access to **`/admin/employees`**, **`/admin/mantis-sync`**, **`/admin/mail-test`**, and **`/admin/tests`**.

**`/admin/mantis-sync`** — import projects, users, and tickets from a MantisBT MySQL/MariaDB database. A **Test Run** mode (on by default) calculates and previews all changes without saving anything. MantisBT access levels map to Taskify roles: Viewer/Reporter/Updater → Contact, Developer → Staff, Project Manager → Manager. Projects that already exist in Taskify are pre-unchecked in the selection.
- Create new employee accounts with optional **Admin** or **Manager** roles.
- Edit an employee's name, email address, or password (pencil button).
- Activate/deactivate or delete employee accounts.
- Link or unlink GitHub accounts for any employee.

**`/admin/mail-test`** — displays the active mail configuration (password masked) and sends a raw SMTP test email to any address, bypassing Flask-Mail so the exact error is shown if delivery fails.

**`/admin/tests`** — runs a full health check: database connectivity, configuration completeness, SMTP reachability, inbound-email thread status, GitHub API access, and functional tests (ticket/employee/contact CRUD, status transitions, assignment, watching, deletion cascade). Infrastructure checks are read-only; functional tests create and immediately delete sentinel records.

Admins can also **delete any ticket** from the ticket detail page (sidebar → Delete Ticket). This permanently removes the ticket, all messages and attachments, the audit log, assignment, watches, and the upload directory on disk.

**Editing privileges:** Admins can edit managers and staff, but not other admins. Managers can edit staff only. Password fields are optional — leave blank to keep the current password.

**Role summary:**

| Role | Dashboard default | Manage contacts | Manage employees |
|---|---|---|---|
| Staff | My Tickets | — | — |
| Manager | All Tickets | Create, edit, activate/deactivate, delete | — |
| Admin | All Tickets | ✓ (via manager page) | Create, edit, activate/deactivate, delete |

---

## Help pages

Each role gets a tailored manual at **`/help`** (employees) and **`/contact/help`** (contacts), rendered from Markdown with a sticky table-of-contents sidebar.

| Role | Default manual | Can switch to |
|------|---------------|---------------|
| Admin | `manual-admin` | All four manuals |
| Manager | `manual-manager` | — |
| Staff | `manual-employee` | — |
| Contact | `manual-contacts` | — |

Admins see a button project in the help page header to switch between all four manuals (`?manual=<stem>` query param).

Manuals are bilingual. When the user's session language is German, the route serves `<name>.de.md` if it exists, falling back to the English file. Adding a third language requires only a new `<name>.<locale>.md` file — no code changes.

---

## Multilanguage

The UI ships in **English** and **German**. Users switch language via the globe icon in the navbar. The choice is stored in the session.

### Adding a new language

```bash
pybabel init -i messages.pot -d translations -l fr
# Fill in msgstr entries in translations/fr/LC_MESSAGES/messages.po
pybabel compile -d translations
```

Then add `'fr'` to `BABEL_SUPPORTED_LOCALES` in `config.py` and a link in `templates/base.html`.

### Updating translations after code changes

```bash
pybabel extract -F babel.cfg -k _l -o messages.pot .
pybabel update -i messages.pot -d translations
# edit .po files, then:
pybabel compile -d translations
```

---

## Project Structure

```
taskify/
├── CLAUDE.md                   # Rules for Claude Code; details in docs/claude/
├── app.py                      # Setup, routes and shared logic
├── mails.py                    # Outgoing mail and notifications
├── inbound.py                  # Incoming mail (IMAP, Microsoft Graph) and its commands
├── ai.py                       # AI functions
├── mantis.py                   # MantisBT synchronisation
├── selftests.py                # Mail test and admin self-tests
├── models.py                   # SQLAlchemy models
├── config.py                   # Environment-based configuration
├── dbtool.py                   # Database settings for backup.sh and restore.sh
├── tests/                      # python -m unittest, snapshot.json
├── requirements.txt
├── backup.sh                   # Cron-ready backup script (DB, uploads, application)
├── restore.sh                  # Interactive restore script with safety snapshot
├── deploy.sh                   # Deploy to the production server (from main only)
├── .env                        # Local secrets — never commit (gitignored)
├── .env.example                # Template committed to version control
├── babel.cfg                   # pybabel extraction config
├── messages.pot                # Translation template (generated)
├── translations/
│   ├── de/LC_MESSAGES/         # German catalogue (messages.po, compiled messages.mo)
│   └── en/LC_MESSAGES/         # English catalogue
├── docs/
│   ├── manual-employee.md      # In-app help: employee (EN; .de.md for German)
│   ├── manual-manager.md       # In-app help: manager extras
│   ├── manual-admin.md         # In-app help: admin reference
│   ├── manual-contacts.md     # In-app help: contacts (the portal users)
│   └── claude/                 # Notes for Claude Code, read when needed
├── templates/                  # Jinja2: base layout, ticket pages, admin/, contact/,
│                               #   manager/, mail/ (e-mail layout)
├── static/
│   ├── style.css, *.js         # Own styles and small page scripts
│   └── vendor/                 # Bootstrap, icons, Inter font, Quill (served locally)
└── uploads/                    # Uploaded attachments (gitignored)
```

---

## Data Model

The full definitions are in `models.py`; table names carry `TASKIFY_TABLE_PREFIX` on a database server.

```
Employee     — username, email, password_hash (nullable), is_admin, is_manager, is_active,
               ai_enabled, github_id/github_login, preferences (JSON), last_seen_at,
               setup token, mantis_imported
Project      — name (unique), shared_tickets            [contacts sit in projects; formerly "groups"]
Contact      — email (unique), name, password_hash, is_active, created_by → Employee,
               last_seen_at, invited_at, setup token, mantis_imported   [formerly "customers"]
               ↔ projects (many-to-many, table contact_projects)
ContactEmail — contact, email: further addresses of a contact
Ticket       — token (UUID, status link), submitter_email, subject, body, status, locale,
               internal_title, is_internal, project → Project (nullable), mantis_id,
               github_pr_url/github_pr_title/github_sync, satisfaction_*, created/updated_at
Assignment   — ticket (unique), employee                      [one per ticket]
Message      — ticket, employee (null = contact reply), body (HTML), is_contact_visible,
               is_contact_reply, sender_email, author_name, from_mailbox, created/edited_at
TicketEvent  — ticket, employee (nullable), event_type, from_value, to_value   [activity log]
TicketWatch  — ticket, employee or contact (one of the two)
Attachment   — ticket, message (nullable), filename (UUID on disk), original_filename, size
InlineImage  — id (unguessable), ticket, ext                   [images within texts]
InboundMail  — key, ticket, conversation, attempts, processed_at   [mails already handled]
MailDomain   — domain, project → Project                           [Admin → Mail Domains]
```

**Ticket statuses:** `open` → `in_progress` → `resolved` → `closed`

---

## Emails sent

| Trigger | Recipient |
|---|---|
| Ticket submitted | Submitter — confirmation + status link |
| Status changed | Submitter — new status; all watchers (except the employee who changed it) |
| Employee adds any message | All watchers (except the author) |
| Employee adds contact-visible message | Submitter — message content |
| Contact replies on status page or by mail | Assignee (or all active employees if unassigned); all watchers |
| New ticket created | Responsible employees of its project (all active employees without project); `NEW_TICKET_NOTIFY` for web-form tickets |
| Ticket assigned | The new assignee |
| Employee mentioned in a message | The employee |
| Manager creates a contact account, or invites contacts | Contact — link to set a password |

---

## Backups

`backup.sh` in the project root creates a timestamped, compacted database backup, a snapshot of the uploads and an archive of what is needed to run the application (Python files, `requirements.txt`, `.env`, templates, static files, help pages, translations and the backup scripts; restore it with `tar -xzf taskify-app-<time>.tar.gz -C /opt`, then recreate `.venv`), then prunes older files: either by age (`-k DAYS`) or, to save space, staggered with `-r 7,4,6`, which keeps the newest backup of each of the last 7 days, 4 weeks and 6 months. Nothing is rotated away after a run with errors. The uploads snapshot (`taskify-uploads-<time>/`) consists of hard links: as uploads are never changed, a file takes space once, however many backups hold it. It protects against deleted files, not against a failing disk; for that, copy the backup folder elsewhere (e.g. `rsync -aH`, which keeps the links).

```bash
# Test manually first
/opt/taskify/backup.sh -d /var/backups/taskify -v

# Check exit code — 0 = success, 1 = something failed
echo $?
```

### Cron setup

```bash
# Add to crontab (run 'crontab -e' as the taskify user or root)
0 22 * * * umask 077 && /opt/taskify/backup.sh -d /var/backups/taskify -r 7,4,6 >> /var/log/taskify/backup.log 2>&1
```

Cron only sends mail when the script exits with a non-zero code, so failures are reported automatically.

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `-d DIR` | `./backups` | Destination directory |
| `-k DAYS` | `14` | Days of backups to keep |
| `-r D,W,M` | off | Staggered rotation instead of `-k`, e.g. `7,4,6` |
| `-v` | off | Verbose output |

### What gets backed up

| File | Description |
|------|-------------|
| `taskify-db-<timestamp>.sqlite3` | Hot copy of the database, safe to create while the app is running |
| `taskify-uploads-<timestamp>/` | Snapshot of all ticket attachments (hard links) |
| `taskify-app-<timestamp>.tar.gz` | What is needed to run the application, including `.env` |

The database is taken from the app's configuration (environment and `.env`, read through `dbtool.py`); the default is `instance/taskify.db`. A database server is saved into an SQLite file holding only Taskify's tables. The uploads path is read from `UPLOAD_FOLDER`, defaulting to `uploads/`.

### Copy in S3 (optional)

Set `TASKIFY_BACKUP_S3=s3://my-bucket/taskify` in `.env`. Each run of `backup.sh` then also copies the database backup to `db/`, the application archive to `app/` and new uploads to `uploads/` below that address, encrypted (SSE-S3). The application archive contains `.env`, so keep the bucket private.

The server needs the AWS command line. On EC2 the instance role can supply the credentials; elsewhere, or if you prefer a user of its own, set `TASKIFY_BACKUP_S3_ACCESS_KEY` and `TASKIFY_BACKUP_S3_SECRET_KEY` (and `TASKIFY_BACKUP_S3_REGION` if needed). For an S3-compatible provider also set `TASKIFY_BACKUP_S3_ENDPOINT`; no server-side encryption is requested then, so switch it on at the provider. Give role or user these rights: Without `s3:DeleteObject` a broken or hijacked server cannot delete earlier backups; switch on bucket versioning so that it cannot overwrite them for good either.

```json
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::my-bucket"},
  {"Effect": "Allow", "Action": "s3:PutObject", "Resource": "arn:aws:s3:::my-bucket/taskify/*"}
]}
```

To remove old copies add lifecycle rules for `taskify/db/` and `taskify/app/`, never for `taskify/uploads/`. To restore, fetch the files with rights to read them and run `restore.sh` on that folder (`<time>` as in the file name):

```bash
aws s3 cp s3://my-bucket/taskify/db/taskify-db-<time>.sqlite3 /tmp/restore/
aws s3 sync s3://my-bucket/taskify/uploads /tmp/restore/taskify-uploads-<time>
/opt/taskify/restore.sh -d /tmp/restore -t <time>
```

### Restoring

Use `restore.sh`. Run it without arguments for an interactive menu:

```bash
/opt/taskify/restore.sh -d /var/backups/taskify
```

```
Available backups (newest first):

   1)  2026-03-05T0200   db 1.2M, uploads 4.8M
   2)  2026-03-04T0200   db 1.1M, uploads 4.7M

Enter number to restore (or q to quit): 1
```

Before overwriting anything, the script saves a **safety snapshot** of the current database and uploads to a `pre-restore-<timestamp>/` folder inside the backup directory, so you can roll back the rollback if needed.

```bash
# Restore latest backup non-interactively
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -y

# Preview what would happen without changing anything
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -n

# Restore without managing the systemd service (e.g. non-systemd host)
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -s ''
```

| Flag | Default | Description |
|------|---------|-------------|
| `-d DIR` | `./backups` | Directory containing backup files |
| `-t TIMESTAMP` | interactive | Timestamp to restore, or `latest` |
| `-s SERVICE` | `taskify` | systemd service to stop/start; `''` to skip |
| `-y` | off | Skip confirmation prompt |
| `-n` | off | Dry run — show what would happen |

---

## Contacts and projects (renamed tables)

Contacts used to be called customers and projects groups. On the first start of this version the app renames the tables and columns itself (`customers` → `contacts`, `groups` → `projects`, `customer_groups` → `contact_projects`, `customer_emails` → `contact_emails`, `employee_groups` → `employee_projects`, the columns `customer_id` → `contact_id`, `group_id` → `project_id`, `is_customer_visible` → `is_contact_visible`, `is_customer_reply` → `is_contact_reply`, and the kinds of history events). Nothing is lost and nothing needs to be done, but:

- **Back up the database first** (`backup.sh`). The rename cannot be undone by the app; to go back, restore the backup and run the old version.
- **Database servers:** MariaDB 10.5.2 or newer, or MySQL 8.0 or newer, is needed to rename columns; the app stops with a message on an older server. Tables of other applications in a shared database (such as MantisBT) are not touched. This has been tried on SQLite, MariaDB 11.8 and PostgreSQL 16, each with a table prefix.
- A backup taken before the rename can be restored into this version; the rename runs again at the next start.
- **Addresses:** `/customer/…` is now `/contact/…`, `/manager/customers` is `/manager/contacts`, `/manager/groups/…` is `/manager/projects/…`. The old ones redirect, so links in earlier mails and bookmarks keep working (`/status/<token>` did not change).
- **Settings:** `CUSTOMER_AUTO_MAILS` and `INBOUND_CUSTOMERS_ONLY` are now `CONTACT_AUTO_MAILS` and `INBOUND_CONTACTS_ONLY`. The old names still work; an existing `.env` needs no change.
- Contacts have to log in once more after the update (the name of their session entry changed).

---

## Migrating an existing database

The app creates missing tables and adds the newest columns itself on startup. Only a database from the first months of Taskify (before the satisfaction rating of tickets existed) lacks columns that the app does not add on its own: for such a database run those statements of the following list whose columns or tables are still missing, **before** the first start of a new version. A fresh install or any more recent database needs none of them. The statements are written for SQLite and use the table names of that time (`customers`, `groups`); the app renames them at its first start (see above). On a database server adapt the types.

```sql
-- Added in the initial multi-feature release
ALTER TABLE employees ADD COLUMN is_manager    BOOLEAN      NOT NULL DEFAULT 0;
ALTER TABLE employees ADD COLUMN github_id     VARCHAR(50);
ALTER TABLE employees ADD COLUMN github_login  VARCHAR(100);
ALTER TABLE tickets   ADD COLUMN github_pr_url VARCHAR(500);

CREATE TABLE IF NOT EXISTS customers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    email         VARCHAR(120) UNIQUE NOT NULL,
    name          VARCHAR(120) NOT NULL,
    password_hash VARCHAR(256) NOT NULL,
    is_active     BOOLEAN NOT NULL DEFAULT 1,
    created_by_id INTEGER REFERENCES employees(id),
    created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Added later: GitHub issue title cache and user preferences
ALTER TABLE tickets   ADD COLUMN github_pr_title VARCHAR(500);
ALTER TABLE employees ADD COLUMN preferences      TEXT;

-- Added later: ticket activity / audit log
CREATE TABLE IF NOT EXISTS ticket_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   INTEGER NOT NULL REFERENCES tickets(id),
    employee_id INTEGER REFERENCES employees(id),
    event_type  VARCHAR(50)  NOT NULL,
    from_value  VARCHAR(500),
    to_value    VARCHAR(500),
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Added later: company field for customers (superseded by many-to-many below)
ALTER TABLE customers ADD COLUMN company VARCHAR(120);

-- Added later: multi-company support
CREATE TABLE IF NOT EXISTS companies (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       VARCHAR(120) UNIQUE NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS customer_companies (
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    company_id  INTEGER NOT NULL REFERENCES companies(id),
    PRIMARY KEY (customer_id, company_id)
);
-- Migrate existing single-company data:
INSERT OR IGNORE INTO companies (name)
    SELECT DISTINCT company FROM customers WHERE company IS NOT NULL AND company != '';
INSERT OR IGNORE INTO customer_companies (customer_id, company_id)
    SELECT c.id, co.id FROM customers c
    JOIN companies co ON co.name = c.company
    WHERE c.company IS NOT NULL AND c.company != '';
-- The old company column can be dropped once data is verified:
-- ALTER TABLE customers DROP COLUMN company;

-- Added later: employee-assigned internal title for tickets
ALTER TABLE tickets ADD COLUMN internal_title VARCHAR(200);

-- Added later: ticket watch subscriptions
CREATE TABLE IF NOT EXISTS ticket_watches (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id   INTEGER NOT NULL REFERENCES tickets(id),
    employee_id INTEGER NOT NULL REFERENCES employees(id),
    created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (ticket_id, employee_id)
);

-- Added later: projects (these tables were called groups; the app renames them, see above)
CREATE TABLE IF NOT EXISTS groups (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    name       VARCHAR(120) UNIQUE NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS customer_groups (
    customer_id INTEGER NOT NULL REFERENCES customers(id),
    group_id    INTEGER NOT NULL REFERENCES groups(id),
    PRIMARY KEY (customer_id, group_id)
);
ALTER TABLE tickets ADD COLUMN group_id INTEGER REFERENCES groups(id);

-- Added later: ticket locale (for submitter emails in their language)
ALTER TABLE tickets ADD COLUMN locale VARCHAR(10) NOT NULL DEFAULT 'en';

-- Added later: MantisBT import tracking (for revert support)
ALTER TABLE employees ADD COLUMN mantis_imported BOOLEAN NOT NULL DEFAULT 0;
ALTER TABLE customers ADD COLUMN mantis_imported BOOLEAN NOT NULL DEFAULT 0;
```

---

## Deploying to Production

### 1 — Prepare the server

A Linux server (Ubuntu/Debian) with Python 3.10+ is recommended. The steps below use **nginx + gunicorn** and assume the app lives at `/opt/taskify`.

```bash
# Install system packages
sudo apt update && sudo apt install -y python3-venv python3-pip nginx

# Create app directory and user
sudo useradd -r -s /bin/false taskify
sudo mkdir -p /opt/taskify
sudo chown taskify:taskify /opt/taskify

# Clone / copy files
cd /opt/taskify
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install gunicorn        # production WSGI server
```

### 2 — Production `.env`

```dotenv
SECRET_KEY=replace-with-64-random-chars   # openssl rand -hex 32

DATABASE_URL=sqlite:////opt/taskify/instance/taskify.db

PUBLIC_TICKETS=true   # or false for internal-only use
APP_BASE_URL=https://yourdomain.com   # used for links in e-mails

MAIL_SERVER=email-smtp.us-east-1.amazonaws.com
MAIL_PORT=587
MAIL_USE_TLS=true
MAIL_USERNAME=your_smtp_user
MAIL_PASSWORD=your_smtp_password
MAIL_DEFAULT_SENDER=support@yourdomain.com
MAIL_SENDER_NAME="Your Company Support"

BABEL_DEFAULT_LOCALE=en

GITHUB_CLIENT_ID=your_oauth_app_client_id
GITHUB_CLIENT_SECRET=your_oauth_app_client_secret
GITHUB_ORG=your-org-name
GITHUB_TOKEN=github_pat_xxxxxxxxxxxxxxxxxxxx
```

> **AWS SES:** Sandbox mode only delivers to verified addresses. Request production access under **SES → Account dashboard → Request production access**. Generate SMTP credentials under **SES → SMTP settings**.

### 3 — systemd service

Create `/etc/systemd/system/taskify.service`:

```ini
[Unit]
Description=Taskify support ticket system
After=network.target

[Service]
User=taskify
Project=taskify
WorkingDirectory=/opt/taskify
EnvironmentFile=/opt/taskify/.env
ExecStart=/opt/taskify/.venv/bin/gunicorn \
    --workers 2 \
    --bind 127.0.0.1:8000 \
    --access-logfile /var/log/taskify/access.log \
    --error-logfile  /var/log/taskify/error.log \
    app:app
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo mkdir -p /var/log/taskify
sudo chown taskify:taskify /var/log/taskify
sudo systemctl daemon-reload
sudo systemctl enable --now taskify
```

### 4 — nginx reverse proxy

Create `/etc/nginx/sites-available/taskify`:

```nginx
server {
    listen 80;
    server_name yourdomain.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name yourdomain.com;

    ssl_certificate     /etc/letsencrypt/live/yourdomain.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/yourdomain.com/privkey.pem;

    client_max_body_size 20M;   # match MAX_CONTENT_LENGTH in config.py

    # Block direct access to uploaded files — the app serves them with auth checks
    location /uploads/ { deny all; }

    location / {
        proxy_pass         http://127.0.0.1:8000;
        proxy_set_header   Host              $host;
        proxy_set_header   X-Real-IP         $remote_addr;
        proxy_set_header   X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header   X-Forwarded-Proto $scheme;
    }
}
```

```bash
sudo ln -s /etc/nginx/sites-available/taskify /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl reload nginx
```

Obtain a free TLS certificate with Certbot:

```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d yourdomain.com
```

### 5 — Alternative: Caddy (automatic HTTPS)

If you prefer Caddy over nginx + Certbot, create a `Caddyfile` in `/opt/taskify`:

```caddy
yourdomain.com {
    reverse_proxy 127.0.0.1:8000

    # Block direct access to upload directory
    @uploads path /uploads/*
    respond @uploads 403
}
```

```bash
sudo apt install -y debian-keyring debian-archive-keyring apt-transport-https
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' | sudo gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' | sudo tee /etc/apt/sources.list.d/caddy-stable.list
sudo apt update && sudo apt install caddy
sudo systemctl enable --now caddy
```

### 6 — Initialize / migrate the database

No manual step is needed for a fresh install: on every start (Gunicorn, `flask`, or `python app.py`) the app creates missing tables and adds recently introduced columns. With several workers, only one does this at a time.

Very old databases may additionally need statements from the **Migrating an existing database** section above. Back up the database first.

Restart the service after an update:

```bash
sudo systemctl restart taskify
```

### 7 — Update the GitHub OAuth callback URL

After going to production, update the callback URL in your GitHub OAuth App settings:

**github.com → Settings → Developer settings → OAuth Apps → Taskify → Edit**

Change the Authorization callback URL from `http://localhost:5000/auth/github/callback` to `https://yourdomain.com/auth/github/callback`.

### 8 — Production checklist

- [ ] `SECRET_KEY` is a long random string (not the dev default)
- [ ] `APP_BASE_URL` is the public address
- [ ] Real SMTP credentials configured and tested
- [ ] HTTPS enabled with a valid certificate
- [ ] `nginx` or `Caddy` blocks direct access to `/uploads/`
- [ ] `gunicorn` running as a non-root user via systemd
- [ ] GitHub OAuth callback URL updated to the production domain
- [ ] `backup.sh` scheduled in cron (see [Backups](#backups) section below)
- [ ] `PUBLIC_TICKETS` set appropriately for your use case
- [ ] Fine-grained GitHub PAT approved by org admin (if `GITHUB_ORG` is set)
