# Taskify – Admin Guide

Admins have full access to everything available to managers and employees, plus the capabilities described here.

The **Help** page lets you switch between all four manuals (Employee, Manager, Admin, Contact) using the button project in the top-right corner.

## Table of Contents

1. [Employee Management](#1-employee-management)
2. [Deleting Tickets](#2-deleting-tickets)
3. [GitHub Integration](#3-github-integration)
4. [MantisBT Sync](#4-mantisbt-sync)
5. [Mail Test](#5-mail-test)
6. [System Tests](#6-system-tests)
7. [Environment Variables](#7-environment-variables)
8. [Inbound Email](#8-inbound-email)
9. [Emergency Procedures](#9-emergency-procedures)


---

## 1. Employee Management

Go to **Admin → Employees**.

### Creating an employee

Fill in **Name**, **Email**, and **Password**, then tick *Admin privileges* or *Manager privileges* if needed. Click **Create**. The employee can log in immediately.

### Roles

| Role | Can do |
|------|--------|
| Staff | Handle tickets |
| Manager | Handle tickets + manage contacts and projects + edit staff |
| Admin | Full access including employee management and system configuration |

### AI functions per employee

The **AI** switch in the employee list turns the AI functions off or on for a single employee; new employees have them unless you untick **AI functions**. Without them the employee sees no AI buttons or AI instructions, and requests are refused. The switch only matters while `AI_ENABLED` is on.

### Editing

Click the pencil icon to change an employee's name, email, or password.

- Admins can edit any employee except themselves.
- Managers can edit staff-level employees only.
- Leave the password field blank to keep the current password.
- To change a role, use the same edit form and tick or untick *Admin privileges* / *Manager privileges*. You cannot change your own role. Removing the last active admin's role is blocked.

### Deactivating / reactivating

Click **Deactivate** to block a login without deleting the account. The employee's history and ticket assignments are preserved. Click **Activate** to restore access.

An admin cannot deactivate their own account or another admin's account.

### Deleting

Click the trash icon to permanently delete an employee. This cannot be undone. The employee must be deactivated first; you cannot delete the currently logged-in account.

---

## 2. Deleting Tickets

Open the ticket and scroll to the bottom of the sidebar. Click **Delete Ticket** and confirm the prompt.

Deletion permanently removes:
- All messages and internal notes
- All file attachments (from the database and from disk)
- Status history and audit events
- Assignment and watch subscriptions

This action cannot be undone. The submitter is not notified.

---

## 3. GitHub Integration

Employees can log in with **Login with GitHub** if their GitHub account is linked.

### Linking

On the Employees page, enter the employee's GitHub username in the *GitHub* column and click **Link**. The app calls the GitHub API to verify the username exists and stores the login name.

### Unlinking

Click **✕** next to the linked username. The employee's password login is unaffected.

### Required configuration

Set the following environment variables (see [Environment Variables](#7-environment-variables)):

| Variable | Description |
|----------|-------------|
| `GITHUB_CLIENT_ID` | OAuth App client ID from GitHub |
| `GITHUB_CLIENT_SECRET` | OAuth App client secret |

Create the OAuth App at *GitHub → Settings → Developer settings → OAuth Apps*. Set the **Authorization callback URL** to `https://<your-domain>/github/callback`.

---

## 4. MantisBT Sync

Go to **Admin → MantisBT Sync** to import data from an existing MantisBT installation.

### How it works

1. Enter the **MySQL/MariaDB connection details** for your MantisBT database and click **Load Preview**.
2. The preview panel shows three tabs — **Projects**, **Users**, and **Tickets** — each with a filter input and checkboxes.
3. Select what to import and click **Start Test Run** (dry run is on by default) to verify what would happen without saving anything.
4. Uncheck **Test Run** and click **Start Sync** to apply the changes.

### Role mapping

MantisBT access levels are mapped to Taskify roles as follows:

| MantisBT level | Taskify role |
|----------------|--------------|
| Viewer / Reporter / Updater | Contact |
| Developer | Staff employee |
| Project manager | Manager employee |

### Last login

The preview shows when each user last logged in to MantisBT, those in use first. Accounts blocked in MantisBT are marked; *Alle* leaves them out, and if you import them they are created deactivated and not invited. In Taskify, employees and contacts show below their status when the account was last used.

### Tickets

The projects of the chosen tickets are created with them, also those disabled in MantisBT. When in doubt, things stay *internal*: private issues become internal tickets (contacts neither see them nor get e-mail about them; can be changed on the ticket). Private notes, notes of deleted accounts, *steps to reproduce* and *additional information* become internal notes. The Mantis number is shown on the ticket and can be searched. Import users **before or with** the tickets, otherwise assignees are missing; a second run does not add them. Authors without a Taskify account are named in the note. A dry run also counts which attachments are found; if files are in another folder, enter it as upload path. Each ticket is stored on its own: after an interruption a new run goes on with the rest.

### Invitations

The import sends **no e-mail** unless **Einladungen verschicken** (send invitations) is ticked. If it is, new employees and managers get a link to set their password at once; contacts are never mailed by the import; invite them together under *Contacts*: tick them (*Select contacts not yet invited*) and choose **Invite selected**. Those already invited or using their account are skipped; send a new link to one of them with the password reset. Invite people later under *Admin → Employees* or *Contacts* by resetting their password. Note that employees who were not invited are active too and get notifications, for example about new tickets without a project. Deactivate accounts which should not.

### Project handling

- MantisBT projects are imported as Taskify **Projects**.
- Projects that already exist in Taskify (matched by name) are shown with a *Already exists* badge and pre-unchecked — only new projects are selected by default.
- Contacts are assigned to newly created projects based on their MantisBT project memberships. Memberships for pre-existing projects are left unchanged.

### Ticket mapping

| MantisBT status | Taskify status |
|-----------------|----------------|
| New / Feedback / Acknowledged / Confirmed | Open |
| Assigned | In Progress |
| Resolved | Resolved |
| Closed | Closed |

Tickets already imported (detected by the `[mantis:ID]` tag in the internal title) are skipped.

### Dry run

The **Test Run** checkbox is on by default. In test run mode all changes are calculated and counted, but nothing is saved to the database and no setup emails are sent to new users. The result flash message shows what *would* have happened.

### Required configuration

The MantisBT database connection can be pre-filled via environment variables:

| Variable | Description |
|----------|-------------|
| `MANTIS_DB_HOST` | MySQL/MariaDB hostname |
| `MANTIS_DB_PORT` | Port (default `3306`) |
| `MANTIS_DB_NAME` | Database name (default `bugtracker`) |
| `MANTIS_DB_USER` | Database username |
| `MANTIS_DB_PASS` | Database password |
| `MANTIS_TABLE_PREFIX` | Table prefix (default `mantis_`) |

---

## 5. Mail Test

Go to **Admin → Mail Test** to send a test email to any address. Use this to verify your SMTP configuration is working before relying on notifications.

The result shows whether the message was accepted by the server. Check the target inbox (and spam folder) to confirm delivery.

---

## 6. System Tests

Go to **Admin → System Tests** to run a full health check of the application.

Tests are grouped into two categories:

**Infrastructure checks** — read-only, safe to run at any time (the category *Configuration* includes the installed **Version**; the version number is the file `VERSION`, the build details are written by `deploy.sh`):
- Database connectivity
- Configuration completeness (secret key, upload folder, app name, public ticket mode)
- Email configuration and SMTP connectivity
- Inbound email configuration and thread health
- GitHub OAuth configuration and API reachability

**Functional tests** — create and immediately delete real records in the database:
- Ticket CRUD, status transitions, replies, assignment, watching
- Employee creation, password change, activation toggle
- Contact creation, project membership, activation toggle

Functional test records use the reserved domain `@taskify-test.invalid` and are purged at the start of each run, so leftover records from aborted runs are cleaned up automatically.

Results show **Pass**, **Fail**, **Warn**, or **Info**. Click the chevron on any row to expand the step-by-step detail log.

---

## 7. Environment Variables

All configuration is done via environment variables (or a `.env` file in the project root).

| Variable | Default | Description |
|----------|---------|-------------|
| `SECRET_KEY` | insecure default | Flask session signing key — **must be changed in production** |
| `DATABASE_URL` | `sqlite:///taskify.db` | SQLAlchemy connection string |
| `UPLOAD_FOLDER` | `uploads/` | Directory for ticket attachments |
| `APP_NAME` | `Taskify` | Displayed in the UI and emails |
| `PUBLIC_TICKETS` | `false` | Set to `true` to allow anonymous ticket submission |
| `PRIVACY_URL` | — | Link (`https://…`) to your privacy policy; shown in the footer and under the submit form. Empty: no link. The system test *Configuration / Privacy policy* checks it |
| `MAIL_SERVER` | — | SMTP hostname |
| `MAIL_PORT` | `587` | SMTP port |
| `MAIL_USE_TLS` | `true` | Enable STARTTLS |
| `MAIL_USE_SSL` | `false` | Enable SMTP_SSL (alternative to TLS) |
| `MAIL_USERNAME` | — | SMTP authentication username |
| `MAIL_PASSWORD` | — | SMTP authentication password |
| `MAIL_DEFAULT_SENDER` | — | From address for outgoing emails; `Name <address>` is accepted too |
| `MAIL_SENDER_NAME` | value of `APP_NAME` | Sender name shown to recipients; overrides a name in `MAIL_DEFAULT_SENDER`. Mails with an employee's reply show `employee name (name)`; the address stays the same |
| `MAIL_SUPPRESS_SEND` | `true` | Set to `false` to enable real email sending |
| `MAIL_SENT_COPY` | `true` | Also put employees' answers into "Sent Items" of `GRAPH_MAILBOX` (permission `Mail.ReadWrite`) |
| `NEW_TICKET_NOTIFY` | — | Addresses (comma separated) notified about every ticket created with the web form; the support mailbox is allowed, the mail stays unread there and opens no ticket. Tickets that arrived by mail are not reported |
| `GITHUB_CLIENT_ID` | — | GitHub OAuth App client ID |
| `GITHUB_CLIENT_SECRET` | — | GitHub OAuth App client secret |
| `IMAP_HOST` | — | IMAP server for inbound email |
| `IMAP_PORT` | `993` | IMAP port |
| `IMAP_USER` | — | IMAP login username |
| `IMAP_PASSWORD` | — | IMAP login password |
| `IMAP_FOLDER` | `INBOX` | Mailbox folder to poll |
| `IMAP_INTERVAL` | `60` | Poll interval in seconds |

After changing environment variables, restart the application for changes to take effect.

---

## 8. Inbound Email

When configured, Taskify polls an IMAP mailbox and routes replies back to the correct ticket automatically.

### How it works

1. Every outgoing email to a submitter includes a reply-to address containing the ticket token.
2. The background thread polls the IMAP mailbox every `IMAP_INTERVAL` seconds.
3. Matching replies are attached to the ticket as contact messages.
4. Non-matching emails are left in the mailbox (not deleted).

### Setup

1. Create a dedicated mailbox for Taskify (e.g. `support@example.com`).
2. Set the IMAP environment variables listed above.
3. Point `MAIL_DEFAULT_SENDER` to the same address so replies arrive in the right mailbox.
4. Restart the app. The System Tests page will show whether the IMAP thread is running and can authenticate.

### Empty lines

Texts are shown as typed in the editor: no gap between lines, empty lines as written. Entries imported from mail or MantisBT earlier have to be converted once (back up the database first):

```bash
flask --app app add-empty-lines          # preview
flask --app app add-empty-lines --apply  # convert
```

### Thread health

The inbound email thread is shown on the **System Tests** page under *Inbound email*. If it shows *not running*, check IMAP credentials and restart the app.

---

## 9. Emergency Procedures

### Admin locked out / forgotten password

If no admin can log in, reset a password directly in the database:

```bash
python - <<'EOF'
from app import app, db
from models import Employee
from werkzeug.security import generate_password_hash

with app.app_context():
    emp = Employee.query.filter_by(email='admin@example.com').first()
    emp.password_hash = generate_password_hash('NewSecurePass1!')
    db.session.commit()
    print('Done')
EOF
```

Replace the email and password as needed.

### Resetting a contact password

Open the contact edit form on the **Contacts** page (Admin or Manager), enter a new password, and click **Save**. Leave the password field blank to keep the current password.

### Database and uploads backup

Use `backup.sh` in the project root. It creates a hot database backup (no downtime required) and a compressed archive of all uploaded attachments, then prunes files older than the configured retention period.

```bash
# Run manually
/opt/taskify/backup.sh -d /var/backups/taskify -v

# Add to cron (daily at 02:00)
0 2 * * * /opt/taskify/backup.sh -d /var/backups/taskify >> /var/log/taskify/backup.log 2>&1
```

Options: `-d DIR` destination, `-k DAYS` retention (default 14), `-v` verbose.

**Restoring:**

Run `restore.sh` without arguments for an interactive backup selection menu. Before overwriting anything it saves a safety snapshot of the current state.

```bash
# Interactive — pick from a numbered list
/opt/taskify/restore.sh -d /var/backups/taskify

# Restore latest backup without prompts
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -y

# Dry run to preview without making changes
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -n
```

### Clearing all attachments

Uploaded files are stored in `UPLOAD_FOLDER/<ticket_id>/`. Deleting a ticket via the admin interface removes the upload folder automatically. To reclaim space from any orphaned folders left by other means, delete them manually after confirming the corresponding tickets no longer exist.

---

## AI features with AWS Bedrock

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

If a button reports an error, the details are in the server log (`journalctl -u taskify`). Ticket subjects, descriptions and messages, **including internal notes**, are sent to AWS. An inference profile may process them in other regions than the one configured.

---

## Database

Without any setting Taskify uses SQLite (`instance/taskify.db`). Instead, it can use a database server, either with a database of its own or **shared with another application** such as MantisBT. Configure it in `.env`; the `TASKIFY_DB_*` settings are independent of `MANTIS_DB_*`, which only serve the Mantis import.

```ini
TASKIFY_DB_TYPE=mariadb
TASKIFY_DB_HOST=dbserver
TASKIFY_DB_PORT=3306
TASKIFY_DB_NAME=bugtracker
TASKIFY_DB_USER=taskify
TASKIFY_DB_PASS=secret
TASKIFY_TABLE_PREFIX=taskify_
```

- **Prefix:** put in front of all Taskify tables on a server; SQLite uses none (lower-case letters, digits, `_`). It must differ from the Mantis prefix. Changing it later makes Taskify start with new, empty tables.
- **Rights:** give Taskify its own database user. In a shared database, grant rights on the Taskify tables only, if your server administration allows it; the user needs to create and alter its tables.
- **Priority:** `DATABASE_URL`, if set, wins over `TASKIFY_DB_*`.
- **PostgreSQL** additionally needs the package `psycopg2-binary`; importing data into it is not supported.

### Switching between SQLite and a database server

One line in `.env` decides; the server settings and the prefix can stay:

```ini
TASKIFY_DB_TYPE=sqlite       # local file (instance/taskify.db, or TASKIFY_SQLITE_PATH)
# TASKIFY_DB_TYPE=mariadb    # database server
```

`DATABASE_URL` must not be set, otherwise it wins. Restart the service afterwards. **The data does not move along:** each database keeps its own state. To take the current data with you, export *before* changing the setting and import *after* it:

```bash
sudo systemctl stop taskify
.venv/bin/python dbtool.py export switch.sqlite3             # from the current database
# now change TASKIFY_DB_TYPE in .env
.venv/bin/python dbtool.py info                              # new target?
.venv/bin/python dbtool.py import switch.sqlite3 --replace   # overwrites the target
sudo systemctl start taskify
rm switch.sqlite3                                            # contains all data
```

Uploaded files are used by both and are not part of this; after working in one database, do not continue in an outdated other one, or ticket numbers and files no longer match.

### Moving the existing data

Stop the service, keep the old SQLite file, set up `.env`, then:

```bash
.venv/bin/python dbtool.py info                          # which database is configured?
.venv/bin/python dbtool.py import instance/taskify.db    # SQLite -> configured database
```

The import refuses a database that already holds Taskify data; `--replace` overwrites it. It runs in one transaction. Uploaded files stay where they are. `dbtool.py export FILE` writes the configured database into a new SQLite file, which also works for going back to local operation.

### Backup and restore

`backup.sh` and `restore.sh` read the same configuration. For a database server they write and read SQLite files containing **only Taskify's tables**; a restore leaves the tables of other applications untouched. A backup of the whole shared database remains the job of the server administration.

## Redirecting old Mantis links (Apache)

To lead links such as `https://mantis.pubengine.de/view.php?id=00075` to the imported ticket, add this on the Mantis server to the virtual host of `mantis.pubengine.de`, or to the `.htaccess` in the Mantis directory, there **before** existing rules:

```apache
RewriteEngine On
RewriteCond %{QUERY_STRING} (?:^|&)id=0*(\d+)
RewriteRule ^/?view\.php$ https://taskify.pubengine.de/mantis-tickets/%1? [R=302,L]
```

Requirements: `mod_rewrite` is enabled (`sudo a2enmod rewrite`); for `.htaccess`, `AllowOverride` must permit it. Then reload Apache (`sudo systemctl reload apache2`). Taskify has to be deployed with the `/mantis-tickets/` path first.

Check: `curl -sI "https://mantis.pubengine.de/view.php?id=00075"` shows `302` and `https://taskify.pubengine.de/mantis-tickets/75` as `Location`.

## Project by mail domain

When you add a contact or use **New Ticket**, the project is preselected if all contacts of the domain are in exactly one and the same project (not for free mail providers or your own domain). Under *Admin → Mail Domains* you can give a domain a project: incoming mails from senders without a project then go into it too. Note that a domain listed there may open tickets without a account.
