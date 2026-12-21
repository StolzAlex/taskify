"""The synchronisation with MantisBT on the admin pages."""
import os
import re
import secrets
import threading
import time
import uuid
from datetime import datetime
import json
from flask import render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from flask_babel import gettext as _
from models import db, Employee, Contact, Project, Ticket, Assignment, Message, Attachment, TicketEvent, TicketWatch, InboundMail
import app as core
from app import app
import inbound
import mails


# ---------------------------------------------------------------------------
# Admin – MantisBT synchronisation
# ---------------------------------------------------------------------------

_MANTIS_STATUS_LABEL = {
    10: 'new', 20: 'feedback', 30: 'acknowledged',
    40: 'confirmed', 50: 'assigned', 80: 'resolved', 90: 'closed',
}

def _mantis_details(row):
    """The two further text fields of a Mantis issue, or ''."""
    body = ''
    for title, text in (('Schritte zur Reproduktion', row.steps_to_reproduce),
                        ('Zusätzliche Informationen', row.additional_information)):
        more = _plain_to_html(text)
        if more:
            body += f'<p><strong>{title}</strong></p>{more}'
    return body


def _take_mantis_attachment(ticket_id, message_id, att, upload_path, dry_run, stats):
    """Store an attachment, or in a dry run only see whether its file is there."""
    if dry_run:
        found = _read_mantis_attachment(att, upload_path) is not None
    else:
        found = _save_mantis_attachment(ticket_id, message_id, att, upload_path)
    stats['attachments' if found else 'attachments_skipped'] += 1


_MANTIS_STATUS_MAP = {
    10: 'open',         # new
    20: 'open',         # feedback
    30: 'open',         # acknowledged
    40: 'open',         # confirmed
    50: 'in_progress',  # assigned
    80: 'resolved',     # resolved
    90: 'closed',       # closed
}

# Maps MantisBT access_level → (target_type, is_manager)
# target_type: 'contact' | 'employee'
_MANTIS_ROLE_MAP = {
    10: ('contact', False),   # Betrachter     → Kunde
    25: ('contact', False),   # Melder         → Kunde
    40: ('contact', False),   # Aktualisierer  → Kunde
    55: ('employee', False),   # Entwickler     → Mitarbeiter
    70: ('employee', True),    # Projektleiter  → Manager
}


_NUMBERED_LINE = re.compile(r'\d{1,2}\.\s+\S')
_LETTERED_LINE = re.compile(r'[a-z][.)]\s+\S')


def _typed_outline(lines):
    """Make an outline typed by hand readable without changing its words: a
    numbered heading over text is set bold, points "a.", "b." are indented."""
    lettered = [bool(_LETTERED_LINE.match(line)) for line in lines]
    # a single such line may be an initial or an abbreviation
    out = [f'\u2003\u2003{line}' if lettered[i] and (any(lettered[i - 1:i]) or any(lettered[i + 1:i + 2]))
           else line for i, line in enumerate(lines)]
    if (len(lines) > 1 and _NUMBERED_LINE.match(lines[0]) and len(lines[0]) <= 90
            and not _NUMBERED_LINE.match(lines[1]) and not lines[0].rstrip().endswith(('.', ',', ';'))):
        out[0] = f'<strong>{lines[0]}</strong>'
    return out


def _mantis_wiki_to_html(text: str) -> str:
    """Convert MantisBT wiki markup to HTML suitable for Quill/storage."""
    import re, html as _html
    if not text:
        return ''
    # MantisBT stores Windows line ends, which would hide the paragraphs
    text = text.replace('\r\n', '\n').replace('\r', '\n')

    # 1. HTML-escape everything first so inline patterns are safe
    t = _html.escape(text, quote=False)

    # 2. Block-level: code blocks  {code}...{code} or {code:lang}...{code}
    t = re.sub(
        r'\{code(?::[^}]*)?\}(.*?)\{code\}',
        lambda m: '<pre><code>' + m.group(1).strip() + '</code></pre>',
        t, flags=re.DOTALL | re.IGNORECASE)

    # 3. Block-level: quote blocks  {quote}...{/quote}  or  {quote}...{quote}
    t = re.sub(
        r'\{quote\}(.*?)\{/?quote\}',
        lambda m: '<blockquote>' + m.group(1).strip() + '</blockquote>',
        t, flags=re.DOTALL | re.IGNORECASE)

    # 4. Process remaining text line by line for headings, lists, hr
    raw_lines = t.split('\n')
    out_lines  = []
    ul_open    = False
    ol_open    = False

    def close_lists():
        nonlocal ul_open, ol_open
        buf = ''
        if ul_open: buf += '</ul>'; ul_open = False
        if ol_open: buf += '</ol>'; ol_open = False
        return buf

    for line in raw_lines:
        # Skip lines already wrapped by block handlers
        if re.match(r'\s*<(pre|blockquote)', line):
            out_lines.append(close_lists() + line)
            continue

        # Headings  = H1 =  == H2 ==  up to ======
        m = re.match(r'^(={1,6})\s+(.+?)\s+\1\s*$', line)
        if m:
            lvl = len(m.group(1))
            out_lines.append(close_lists() + f'<h{lvl}>{m.group(2)}</h{lvl}>')
            continue

        # Horizontal rule  ----
        if re.match(r'^-{4,}\s*$', line):
            out_lines.append(close_lists() + '<hr>')
            continue

        # Unordered list  * item  ** nested (flattened to single level)
        m = re.match(r'^\*+\s+(.+)$', line)
        if m:
            if not ul_open:
                if ol_open: out_lines.append('</ol>'); ol_open = False
                out_lines.append('<ul>'); ul_open = True
            out_lines.append(f'<li>{m.group(1)}</li>')
            continue

        # Ordered list  # item  ## nested
        m = re.match(r'^#+\s+(.+)$', line)
        if m:
            if not ol_open:
                if ul_open: out_lines.append('</ul>'); ul_open = False
                out_lines.append('<ol>'); ol_open = True
            out_lines.append(f'<li>{m.group(1)}</li>')
            continue

        out_lines.append(close_lists() + line)

    out_lines.append(close_lists())
    t = '\n'.join(out_lines)

    # 5. Inline: bold '''text'''
    t = re.sub(r"'''(.+?)'''", r'<strong>\1</strong>', t, flags=re.DOTALL)
    # 6. Inline: italic ''text''
    t = re.sub(r"''(.+?)''",   r'<em>\1</em>',         t, flags=re.DOTALL)
    # 7. Inline: underline __text__
    t = re.sub(r'__(.+?)__',   r'<u>\1</u>',           t, flags=re.DOTALL)
    # 8. Inline: monospace @text@
    t = re.sub(r'@(.+?)@',     r'<code>\1</code>',     t)
    # 9. Inline: strikethrough --text-- (requires non-space at edges to avoid em-dashes)
    t = re.sub(r'--(\S.*?\S)--', r'<del>\1</del>',     t)
    # 10. Named links [[URL|label]] then bare [[URL]]
    t = re.sub(r'\[\[([^\]|]+)\|([^\]]+)\]\]', r'<a href="\1">\2</a>', t)
    t = re.sub(r'\[\[([^\]]+)\]\]',             r'<a href="\1">\1</a>', t)
    # 11. Auto-link bare URLs (not already inside href="...")
    t = re.sub(r'(?<!href=")(https?://[^\s<>"]+)', r'<a href="\1">\1</a>', t)

    # 12. Wrap remaining non-block lines in paragraphs
    block_tags = ('pre', 'blockquote', 'ul', 'ol', 'li', 'h1', 'h2', 'h3',
                  'h4', 'h5', 'h6', 'hr', 'div')
    parts = []
    for para in re.split(r'\n{2,}', t):
        para = para.strip()
        if not para:
            continue
        if any(para.startswith(f'<{tag}') or para.startswith(f'</{tag}')
               for tag in block_tags):
            parts.append(para)
        else:
            parts.append('<p>' + '<br>'.join(_typed_outline(para.split('\n'))) + '</p>')
    return inbound._add_empty_lines('\n'.join(parts)) or '<p></p>'


# Keep the old name as an alias so nothing else breaks
_plain_to_html = _mantis_wiki_to_html


def _read_mantis_attachment(att_row, mantis_upload_path=None):
    """The content of a Mantis attachment, from disk or database, or None."""
    diskfile = getattr(att_row, 'diskfile', None) or ''
    folder   = getattr(att_row, 'folder',   None) or ''
    basename = os.path.basename(diskfile) or diskfile

    candidates = []
    # 1. Original Mantis path from DB columns (works when on the same server)
    if folder and diskfile:
        candidates.append(os.path.join(folder, diskfile))
    # 2. Provided upload path + bare filename
    if mantis_upload_path and basename:
        candidates.append(os.path.join(mantis_upload_path, basename))
    # 3. Provided upload path + full diskfile (in case it carries subdirs)
    if mantis_upload_path and diskfile and diskfile != basename:
        candidates.append(os.path.join(mantis_upload_path, diskfile))
    # 4. diskfile as-is when it is an absolute path
    if os.path.isabs(diskfile):
        candidates.append(diskfile)

    raw = None
    for path in candidates:
        if path and os.path.isfile(path):
            try:
                with open(path, 'rb') as fh:
                    raw = fh.read()
            except PermissionError:
                app.logger.warning('Permission denied reading Mantis attachment: %s', path)
                return None
            break

    # Fall back to DB-stored content (database-storage mode)
    if not raw:
        blob = att_row.content
        if isinstance(blob, memoryview):
            raw = blob.tobytes()
        elif blob and isinstance(blob, (bytes, bytearray)):
            raw = blob

    if not raw:
        return None

    return raw or None


def _save_mantis_attachment(ticket_id, message_id, att_row, mantis_upload_path=None):
    """Write a Mantis attachment to Taskify's upload folder and create an Attachment record.

    When mantis_upload_path is given, reads from the Mantis upload folder on
    disk using the diskfile column (standard disk-storage mode).
    Otherwise falls back to the DB-stored content blob.
    Returns True on success, False when the file cannot be obtained.
    """
    raw = _read_mantis_attachment(att_row, mantis_upload_path)
    if not raw:
        return False

    ext = os.path.splitext(att_row.filename or '')[1]
    disk_name = f'{uuid.uuid4().hex}{ext}'
    upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], str(ticket_id))
    os.makedirs(upload_dir, exist_ok=True)
    with open(os.path.join(upload_dir, disk_name), 'wb') as fh:
        fh.write(raw)
    attachment = Attachment(
        ticket_id=ticket_id,
        message_id=message_id,
        filename=disk_name,
        original_filename=att_row.filename or att_row.title or disk_name,
        size=len(raw),
    )
    if att_row.date_added:
        attachment.created_at = datetime.utcfromtimestamp(att_row.date_added)
    db.session.add(attachment)
    db.session.flush()
    return True


def _mantis_engine(host, port, dbname, user, password):
    """Create a disposable SQLAlchemy engine for a MantisBT MySQL database."""
    from sqlalchemy import create_engine
    import urllib.parse
    pw  = urllib.parse.quote_plus(password)
    usr = urllib.parse.quote_plus(user)
    return create_engine(
        f'mysql+pymysql://{usr}:{pw}@{host}:{port}/{dbname}',
        connect_args={'connect_timeout': 5},
        pool_pre_ping=True,
    )


@app.route('/admin/mantis-sync')
@login_required
@core.admin_required
def admin_mantis_sync():
    cfg  = app.config
    conn = {
        'host':        cfg.get('MANTIS_DB_HOST', ''),
        'port':        str(cfg.get('MANTIS_DB_PORT', 3306)),
        'dbname':      cfg.get('MANTIS_DB_NAME', 'bugtracker'),
        'user':        cfg.get('MANTIS_DB_USER', ''),
        'password':    cfg.get('MANTIS_DB_PASS', ''),
        'prefix':      cfg.get('MANTIS_TABLE_PREFIX', 'mantis_'),
        'upload_path': cfg.get('MANTIS_UPLOAD_PATH', ''),
    }
    revert_counts = {
        'tickets':   Ticket.query.filter(Ticket.mantis_id.isnot(None)).count(),
        'contacts': Contact.query.filter_by(mantis_imported=True).count(),
        'employees': Employee.query.filter_by(mantis_imported=True).count(),
    }
    return render_template('admin/mantis_sync.html', conn=conn, revert_counts=revert_counts)


@app.route('/admin/mantis-sync/preview', methods=['POST'])
@login_required
@core.admin_required
def admin_mantis_preview():
    from sqlalchemy import text as _sa_text

    host     = request.form.get('host', '').strip()
    port     = request.form.get('port', '3306').strip() or '3306'
    dbname   = request.form.get('dbname', '').strip()
    user     = request.form.get('user', '').strip()
    password = request.form.get('password', '')
    prefix   = request.form.get('prefix', 'mantis_').strip() or 'mantis_'

    if not host or not dbname or not user:
        return jsonify({'error': 'Host, Datenbankname und Benutzer sind erforderlich.'}), 400

    try:
        engine = _mantis_engine(host, port, dbname, user, password)
        p = prefix

        with engine.connect() as con:
            projects = [dict(r._mapping) for r in con.execute(_sa_text(
                f"SELECT id, name, enabled FROM {p}project_table "
                f"ORDER BY enabled DESC, name"
            ))]

            users = [dict(r._mapping) for r in con.execute(_sa_text(
                f"SELECT id, username, realname, email, access_level, "
                f"enabled, login_count, last_visit "
                f"FROM {p}user_table "
                f"WHERE access_level < 90 "
                f"ORDER BY username"
            ))]

            memberships = [dict(r._mapping) for r in con.execute(_sa_text(
                f"SELECT user_id, project_id FROM {p}project_user_list_table"
            ))]

            bugs = [dict(r._mapping) for r in con.execute(_sa_text(
                f"SELECT b.id, b.project_id, b.summary, b.status, b.date_submitted, "
                f"u.email AS reporter_email, u.username AS reporter_username, "
                f"h.username AS handler_username, h.realname AS handler_realname "
                f"FROM {p}bug_table b "
                f"LEFT JOIN {p}user_table u ON u.id = b.reporter_id "
                f"LEFT JOIN {p}user_table h ON h.id = b.handler_id "
                f"ORDER BY b.id ASC"
            ))]

        engine.dispose()

        # Build user → project_ids map
        user_proj: dict = {}
        for m in memberships:
            user_proj.setdefault(m['user_id'], []).append(m['project_id'])
        for u in users:
            u['project_ids'] = user_proj.get(u['id'], [])
            u['enabled'] = bool(u['enabled'])
            # Mantis sets last_visit on creation, so it means nothing before a login
            u['last_login'] = (datetime.utcfromtimestamp(u['last_visit']).strftime('%Y-%m-%d')
                               if u['login_count'] and u['last_visit'] else None)
        # Those in use first: active accounts, the latest login on top
        users.sort(key=lambda u: (u['enabled'], u['last_login'] or ''), reverse=True)

        # Annotate bugs with project name
        proj_map = {row['id']: row['name'] for row in projects}
        for b in bugs:
            b['project_name'] = proj_map.get(b['project_id'], '?')
            b['date_submitted'] = b.get('date_submitted') or 0

        # Mark projects that already exist in Taskify
        existing_names = {
            g.name for g in Project.query.filter(
                Project.name.in_([p['name'][:120] for p in projects])
            ).all()
        } if projects else set()
        for p in projects:
            p['existing'] = p['name'][:120] in existing_names
            p['disabled'] = not p.pop('enabled')

        # Mark users already in Taskify (by email)
        all_emp_emails  = {e.email.lower() for e in Employee.query.with_entities(Employee.email).all()}
        all_cust_emails = {c.email.lower() for c in Contact.query.with_entities(Contact.email).all()}
        existing_emails = all_emp_emails | all_cust_emails
        for u in users:
            u['exists_in_taskify'] = (u.get('email') or '').lower() in existing_emails

        # Mark bugs already imported into Taskify (by mantis ID in internal_title)
        existing_mantis_ids = {
            number for (number,) in db.session.query(Ticket.mantis_id)
            .filter(Ticket.mantis_id.isnot(None))}
        for b in bugs:
            b['exists_in_taskify'] = b['id'] in existing_mantis_ids

        return jsonify({'projects': projects, 'users': users, 'bugs': bugs})

    except Exception as e:
        app.logger.exception('MantisBT preview failed')
        return jsonify({'error': str(e)}), 500


# ── Background sync task store ────────────────────────────────────────────────
# Progress is kept in files: the status request may reach a different Gunicorn
# worker than the one running the sync. Connection parameters are never saved.

def _sync_task_path(task_id):
    return os.path.join(app.instance_path, 'mantis-sync', f'{task_id}.json')


def _save_sync_task(task):
    path = _sync_task_path(task['id'])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    public = {k: v for k, v in task.items() if k not in ('params', 'saved_at')}
    with open(f'{path}.tmp', 'w', encoding='utf-8') as fh:
        json.dump(public, fh)
    os.replace(f'{path}.tmp', path)   # readers never see a half-written file
    task['saved_at'] = time.monotonic()


def _do_mantis_sync(flask_app, task: dict, host_url: str) -> None:
    """Run MantisBT sync in a background thread, writing progress to *task*."""
    from sqlalchemy import text as _sa_text

    def log(msg: str, level: str = 'info') -> None:
        task['log'].append({
            'level': level,
            'msg': msg,
            'time': datetime.utcnow().strftime('%H:%M:%S'),
        })
        # Throttled, because every save rewrites the whole log
        if time.monotonic() - task.get('saved_at', 0) >= 0.5:
            _save_sync_task(task)

    with flask_app.test_request_context(base_url=host_url):
        try:
            pr       = task['params']
            host     = pr['host']
            port     = pr['port']
            dbname   = pr['dbname']
            user     = pr['user']
            password = pr['password']
            prefix   = pr['prefix']
            upload_path     = pr.get('upload_path') or None
            dry_run         = pr['dry_run']
            send_invites    = pr.get('send_invites', False)
            sel_project_ids = pr['sel_project_ids']
            sel_user_ids    = pr['sel_user_ids']
            sel_bug_ids     = pr['sel_bug_ids']
            creator_id      = pr['user_id']
            p = prefix
            stats = task['stats']

            log(f'Verbinde mit {host}:{port}/{dbname}…')
            engine = _mantis_engine(host, port, dbname, user, password)
            _save_sync_task(task)

            with engine.connect() as mcon:

                # A ticket keeps its project, chosen in the list or not
                if sel_bug_ids:
                    id_list = ','.join(str(i) for i in sel_bug_ids)
                    sel_project_ids = sel_project_ids | {
                        row.project_id for row in mcon.execute(_sa_text(
                            f"SELECT DISTINCT project_id FROM {p}bug_table WHERE id IN ({id_list})"))}

                # 1. Projects
                project_map: dict = {}
                new_project_ids: set = set()
                if sel_project_ids:
                    log(f'Importiere {len(sel_project_ids)} Projekt(e)…')
                    id_list = ','.join(str(i) for i in sel_project_ids)
                    for row in mcon.execute(_sa_text(
                        f"SELECT id, name FROM {p}project_table WHERE id IN ({id_list})"
                    )).fetchall():
                        grp = Project.query.filter_by(name=row.name[:120]).first()
                        if not grp:
                            grp = Project(name=row.name[:120])
                            db.session.add(grp)
                            db.session.flush()
                            stats['projects'] += 1
                            new_project_ids.add(row.id)
                        project_map[row.id] = grp

                # 2. Users
                if sel_user_ids:
                    log(f'Importiere {len(sel_user_ids)} Benutzer…')
                    id_list = ','.join(str(i) for i in sel_user_ids)
                    user_rows = mcon.execute(_sa_text(
                        f"SELECT id, username, realname, email, access_level, enabled "
                        f"FROM {p}user_table WHERE id IN ({id_list})"
                    )).fetchall()
                    memb_rows = mcon.execute(_sa_text(
                        f"SELECT user_id, project_id FROM {p}project_user_list_table "
                        f"WHERE user_id IN ({id_list})"
                    )).fetchall()
                    user_proj_map: dict = {}
                    for m in memb_rows:
                        user_proj_map.setdefault(m.user_id, []).append(m.project_id)

                    # Resolve project IDs not already in project_map against existing projects
                    all_user_pids = {pid for pids in user_proj_map.values() for pid in pids}
                    unmapped_user_pids = all_user_pids - set(project_map.keys())
                    if unmapped_user_pids:
                        pid_csv = ','.join(str(i) for i in unmapped_user_pids)
                        for proj in mcon.execute(_sa_text(
                            f"SELECT id, name FROM {p}project_table WHERE id IN ({pid_csv})"
                        )).fetchall():
                            existing_grp = Project.query.filter_by(name=proj.name).first()
                            if existing_grp:
                                project_map[proj.id] = existing_grp

                    for row in user_rows:
                        if not (row.email or '').strip():
                            log(f'Ohne E-Mail-Adresse nicht importiert: {row.username}', 'warning')
                            continue
                        target_type, is_manager = _MANTIS_ROLE_MAP.get(
                            row.access_level, ('contact', False)
                        )
                        display_name = (row.realname or '').strip() or row.username
                        if target_type == 'employee':
                            if Employee.query.filter_by(email=row.email).first():
                                stats['employees_skipped'] += 1
                            else:
                                emp = Employee(
                                    username=display_name, email=row.email,
                                    is_manager=is_manager, is_active=bool(row.enabled),
                                    mantis_imported=True,
                                )
                                emp.set_password(secrets.token_hex(32))
                                db.session.add(emp)
                                db.session.flush()
                                if send_invites and row.enabled and not dry_run:
                                    token     = mails._make_setup_token(emp)
                                    setup_url = core.external_url('setup_password', token=token)
                                    mails.send_setup_email(emp.email, emp.username, setup_url)
                                stats['employees'] += 1
                                log(f'Mitarbeiter importiert: {display_name}')
                        else:
                            existing_cust = mails._contact_by_email(row.email)
                            if existing_cust:
                                cust = existing_cust
                                stats['contacts_skipped'] += 1
                            else:
                                cust = Contact(
                                    email=row.email, name=display_name,
                                    is_active=bool(row.enabled),
                                    created_by_id=creator_id, mantis_imported=True,
                                )
                                cust.set_password(secrets.token_hex(32))
                                db.session.add(cust)
                                db.session.flush()
                                stats['contacts'] += 1
                                log(f'Kunde importiert: {display_name}')
                            for pid in user_proj_map.get(row.id, []):
                                if pid in project_map \
                                        and project_map[pid] not in cust.projects:
                                    cust.projects.append(project_map[pid])

                # 3. Tickets
                if sel_bug_ids:
                    log(f'Lade {len(sel_bug_ids)} Ticket(e) aus MantisBT…')
                    id_list = ','.join(str(i) for i in sel_bug_ids)
                    bug_rows = mcon.execute(_sa_text(
                        f"SELECT b.id, b.project_id, b.summary, b.status, "
                        f"b.date_submitted, b.view_state, "
                        f"u.email AS reporter_email, "
                        f"h.email AS handler_email, h.username AS handler_username, "
                        f"bt.description, bt.steps_to_reproduce, bt.additional_information "
                        f"FROM {p}bug_table b "
                        f"JOIN {p}bug_text_table bt ON bt.id = b.bug_text_id "
                        f"LEFT JOIN {p}user_table u ON u.id = b.reporter_id "
                        f"LEFT JOIN {p}user_table h ON h.id = b.handler_id "
                        f"WHERE b.id IN ({id_list})"
                    )).fetchall()

                    unmapped_pids = {r.project_id for r in bug_rows} - set(project_map.keys())
                    if unmapped_pids:
                        pid_csv = ','.join(str(i) for i in unmapped_pids)
                        for proj in mcon.execute(_sa_text(
                            f"SELECT id, name FROM {p}project_table WHERE id IN ({pid_csv})"
                        )).fetchall():
                            existing_grp = Project.query.filter_by(name=proj.name).first()
                            if existing_grp:
                                project_map[proj.id] = existing_grp

                    # Pre-fetch all monitor (watchlist) entries for selected bugs
                    monitor_map: dict = {}  # bug_id → [email, …]
                    monitor_rows = mcon.execute(_sa_text(
                        f"SELECT m.bug_id, u.email "
                        f"FROM {p}bug_monitor_table m "
                        f"JOIN {p}user_table u ON u.id = m.user_id "
                        f"WHERE m.bug_id IN ({id_list})"
                    )).fetchall()
                    for mr in monitor_rows:
                        monitor_map.setdefault(mr.bug_id, []).append(mr.email)

                    # Names of all accounts, for authors and for the history
                    mantis_names = {
                        r.id: (r.realname or '').strip() or r.username for r in mcon.execute(_sa_text(
                            f"SELECT id, username, realname FROM {p}user_table"))}
                    if not dry_run:
                        db.session.commit()     # projects and users stay, whatever follows

                    task['total_bugs'] = len(bug_rows)
                    log(f'Importiere {len(bug_rows)} Ticket(e)…')

                    for idx, row in enumerate(bug_rows):
                        task['bugs_done'] = idx + 1
                        if Ticket.query.filter_by(mantis_id=row.id).first():
                            stats['tickets_skipped'] += 1
                            continue

                        # Stored ticket by ticket: a failure or a restart keeps the
                        # ones done, and the next run goes on with the rest
                        counted = dict(stats)
                        try:
                            log(f'#{row.id}: {row.summary[:70]}')
                            ticket = Ticket(
                                submitter_email=row.reporter_email or 'mantis-import@taskify.local',
                                subject=row.summary,
                                body=_plain_to_html(row.description),
                                is_internal=row.view_state != 10,
                                status=_MANTIS_STATUS_MAP.get(row.status, 'open'),
                                mantis_id=row.id,
                                locale=inbound._ticket_locale(row.summary, row.description,
                                                      row.steps_to_reproduce, row.additional_information),
                                project_id=project_map[row.project_id].id if row.project_id in project_map else None,
                            )
                            if row.date_submitted:
                                ts = datetime.utcfromtimestamp(row.date_submitted)
                                ticket.created_at = ts
                                ticket.updated_at = ts
                            db.session.add(ticket)
                            db.session.flush()
                            stats['tickets'] += 1

                            if not dry_run:
                                os.makedirs(os.path.join(
                                    flask_app.config['UPLOAD_FOLDER'], str(ticket.id)
                                ), exist_ok=True)

                            if row.handler_email:
                                handler_emp = Employee.query.filter(
                                    Employee.email.ilike(row.handler_email)
                                ).first()
                                if handler_emp:
                                    db.session.add(Assignment(
                                        ticket_id=ticket.id, employee_id=handler_emp.id,
                                    ))

                            # Further fields often hold technical details: staff only
                            details = _mantis_details(row)
                            if details:
                                note = Message(ticket_id=ticket.id, body=details,
                                               author_name='MantisBT')
                                note.created_at = ticket.created_at
                                db.session.add(note)
                            private_notes = []

                            note_rows = mcon.execute(_sa_text(
                                f"SELECT bn.id, bn.date_submitted, bn.view_state, "
                                f"bn.reporter_id, u.email AS reporter_email, bnt.note "
                                f"FROM {p}bugnote_table bn "
                                f"JOIN {p}bugnote_text_table bnt ON bnt.id = bn.bugnote_text_id "
                                f"LEFT JOIN {p}user_table u ON u.id = bn.reporter_id "
                                f"WHERE bn.bug_id = :bid ORDER BY bn.date_submitted"
                            ), {'bid': row.id}).fetchall()

                            for note in note_rows:
                                note_body = _plain_to_html(note.note)
                                att_rows = mcon.execute(_sa_text(
                                    f"SELECT title, filename, diskfile, folder, content, date_added "
                                    f"FROM {p}bug_file_table "
                                    f"WHERE bug_id = :bid AND bugnote_id = :nid"
                                ), {'bid': row.id, 'nid': note.id}).fetchall()
                                if not note_body and not att_rows:
                                    continue
                                # Anything but "public" stays internal, whoever wrote it,
                                # and so do notes of accounts which no longer exist
                                is_public = (note.view_state == 10
                                             and note.reporter_id in mantis_names)
                                emp = cust_author = author = None
                                if note.reporter_email:
                                    emp = Employee.query.filter(
                                        Employee.email.ilike(note.reporter_email)
                                    ).first()
                                    if not emp:
                                        cust_author = mails._contact_by_email(note.reporter_email)
                                if not emp and not cust_author:
                                    author = mantis_names.get(note.reporter_id)
                                msg = Message(
                                    ticket_id=ticket.id,
                                    employee_id=emp.id if emp else None,
                                    body=note_body,
                                    author_name=author,
                                    is_contact_visible=is_public,
                                    is_contact_reply=is_public and bool(cust_author),
                                )
                                if note.date_submitted:
                                    msg.created_at = datetime.utcfromtimestamp(note.date_submitted)
                                db.session.add(msg)
                                db.session.flush()
                                stats['notes'] += 1
                                if not is_public and note.date_submitted:
                                    private_notes.append((note.date_submitted, msg.id))

                                for att in att_rows:
                                    _take_mantis_attachment(ticket.id, msg.id, att, upload_path,
                                                            dry_run, stats)

                            for att in mcon.execute(_sa_text(
                                f"SELECT title, filename, diskfile, folder, content, date_added "
                                f"FROM {p}bug_file_table "
                                f"WHERE bug_id = :bid AND (bugnote_id = 0 OR bugnote_id IS NULL)"
                            ), {'bid': row.id}).fetchall():
                                # Older MantisBT did not link files to notes: one added
                                # together with a private note belongs to that note
                                note_id = next((mid for when, mid in private_notes
                                                if abs((att.date_added or 0) - when) <= 60), None)
                                _take_mantis_attachment(ticket.id, note_id, att, upload_path,
                                                        dry_run, stats)

                            hist_rows = mcon.execute(_sa_text(
                                f"SELECT bh.date_modified, bh.field_name, bh.old_value, "
                                f"bh.new_value, bh.type, u.email AS user_email "
                                f"FROM {p}bug_history_table bh "
                                f"LEFT JOIN {p}user_table u ON u.id = bh.user_id "
                                f"WHERE bh.bug_id = :bid AND bh.type = 0 "
                                f"ORDER BY bh.date_modified"
                            ), {'bid': row.id}).fetchall()

                            for h in hist_rows:
                                actor = (Employee.query.filter(Employee.email.ilike(h.user_email)).first()
                                         if h.user_email else None)
                                if h.field_name == 'status':
                                    try:
                                        from_val = _MANTIS_STATUS_LABEL.get(int(h.old_value), h.old_value)
                                        to_val   = _MANTIS_STATUS_LABEL.get(int(h.new_value), h.new_value)
                                    except (ValueError, TypeError):
                                        from_val, to_val = h.old_value, h.new_value
                                    ev_type = 'status'
                                elif h.field_name in ('handler_id', 'assigned_to'):
                                    ev_type  = 'assignment'
                                    from_val, to_val = (
                                        mantis_names.get(int(v)) if str(v).isdigit() else None
                                        for v in (h.old_value, h.new_value))
                                else:
                                    ev_type  = 'mantis_history'
                                    from_val = f'{h.field_name}: {h.old_value}' if h.old_value else h.field_name
                                    to_val   = h.new_value
                                ev = TicketEvent(
                                    ticket_id=ticket.id,
                                    employee_id=actor.id if actor else None,
                                    event_type=ev_type,
                                    from_value=str(from_val)[:500] if from_val else None,
                                    to_value=str(to_val)[:500]     if to_val   else None,
                                )
                                if h.date_modified:
                                    ev.created_at = datetime.utcfromtimestamp(h.date_modified)
                                db.session.add(ev)
                                stats['history'] += 1

                            # Watchers (bug_monitor_table)
                            for w_email in monitor_map.get(row.id, []):
                                if not w_email:
                                    continue
                                w_emp = Employee.query.filter(Employee.email.ilike(w_email)).first()
                                if w_emp:
                                    if not TicketWatch.query.filter_by(
                                            ticket_id=ticket.id, employee_id=w_emp.id).first():
                                        db.session.add(TicketWatch(
                                            ticket_id=ticket.id, employee_id=w_emp.id))
                                        stats['watches'] += 1
                                else:
                                    w_cust = mails._contact_by_email(w_email)
                                    # no watch for who may not see the ticket
                                    if w_cust and core._contact_may_access(w_cust, ticket) \
                                            and not TicketWatch.query.filter_by(
                                            ticket_id=ticket.id, contact_id=w_cust.id).first():
                                        db.session.add(TicketWatch(
                                            ticket_id=ticket.id, contact_id=w_cust.id))
                                        stats['watches'] += 1
                            if not dry_run:
                                db.session.commit()
                        except Exception as exc:
                            if dry_run:
                                raise
                            db.session.rollback()
                            stats.update(counted)
                            stats['tickets_failed'] = stats.get('tickets_failed', 0) + 1
                            flask_app.logger.exception('MantisBT ticket %s failed', row.id)
                            log(f'#{row.id} nicht importiert: {exc}', 'error')

            if dry_run:
                db.session.rollback()
                log('Testlauf abgeschlossen – keine Änderungen gespeichert.', 'warning')
            else:
                db.session.commit()
                log('Synchronisation abgeschlossen.', 'info')

            engine.dispose()
            task['status'] = 'done'

        except Exception as e:
            db.session.rollback()
            flask_app.logger.exception('MantisBT sync failed')
            log(f'Fehler: {e}', 'error')
            task['status'] = 'error'
            task['error'] = str(e)

        finally:
            _save_sync_task(task)


@app.route('/admin/mantis-sync/execute', methods=['POST'])
@login_required
@core.admin_required
def admin_mantis_execute():
    host     = request.form.get('host', '').strip()
    port     = request.form.get('port', '3306').strip() or '3306'
    dbname   = request.form.get('dbname', '').strip()
    user     = request.form.get('user', '').strip()
    password = request.form.get('password', '')
    prefix      = request.form.get('prefix', 'mantis_').strip() or 'mantis_'
    upload_path = request.form.get('upload_path', '').strip() or None
    dry_run     = request.form.get('dry_run') == '1'
    # Mails to the imported users only when asked for
    send_invites = request.form.get('send_invites') == '1'

    sel_project_ids = {int(x) for x in request.form.getlist('project_ids') if x.isdecimal()}
    sel_user_ids    = {int(x) for x in request.form.getlist('user_ids')    if x.isdecimal()}
    sel_bug_ids     = {int(x) for x in request.form.getlist('bug_ids')     if x.isdecimal()}

    if not host or not dbname or not user:
        return jsonify({'error': 'Host, Datenbankname und Benutzer sind erforderlich.'}), 400
    if not sel_project_ids and not sel_user_ids and not sel_bug_ids:
        return jsonify({'error': 'Nichts zur Synchronisation ausgewählt.'}), 400

    task_id = str(uuid.uuid4())
    task = {
        'id': task_id,
        'status': 'running',
        'log': [],
        'stats': dict(projects=0, contacts=0, contacts_skipped=0,
                      employees=0, employees_skipped=0,
                      tickets=0, tickets_skipped=0,
                      notes=0, attachments=0, attachments_skipped=0,
                      history=0, watches=0),
        'dry_run': dry_run,
        'total_bugs': len(sel_bug_ids),
        'bugs_done': 0,
        'error': None,
        'params': {
            'host': host, 'port': port, 'dbname': dbname,
            'user': user, 'password': password, 'prefix': prefix,
            'upload_path': upload_path, 'dry_run': dry_run, 'send_invites': send_invites,
            'sel_project_ids': sel_project_ids,
            'sel_user_ids': sel_user_ids,
            'sel_bug_ids': sel_bug_ids,
            'user_id': current_user.id,
        },
    }
    _save_sync_task(task)
    host_url = request.host_url
    threading.Thread(
        target=_do_mantis_sync,
        args=(app, task, host_url),
        daemon=True,
    ).start()
    return jsonify({'task_id': task_id})


@app.route('/admin/mantis-sync/task/<task_id>')
@login_required
@core.admin_required
def admin_mantis_task_status(task_id):
    try:
        task_id = str(uuid.UUID(task_id))   # also rules out path traversal
        with open(_sync_task_path(task_id), encoding='utf-8') as fh:
            task = json.load(fh)
    except (ValueError, FileNotFoundError):
        return jsonify({'error': 'Task not found'}), 404
    return jsonify({
        'status':     task['status'],
        'log':        task['log'],
        'stats':      task['stats'],
        'dry_run':    task['dry_run'],
        'total_bugs': task.get('total_bugs', 0),
        'bugs_done':  task.get('bugs_done', 0),
        'error':      task.get('error'),
    })


@app.route('/admin/mantis-sync/revert', methods=['POST'])
@login_required
@core.admin_required
def admin_mantis_revert():
    revert_tickets   = request.form.get('revert_tickets')   == '1'
    revert_contacts = request.form.get('revert_contacts') == '1'
    revert_employees = request.form.get('revert_employees') == '1'

    stats = dict(tickets=0, contacts=0, employees=0)

    try:
        if revert_tickets:
            mantis_tickets = Ticket.query.filter(
                Ticket.mantis_id.isnot(None)
            ).all()
            for ticket in mantis_tickets[:1000]:
                upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], str(ticket.id))
                for att in ticket.attachments.all():
                    disk_path = os.path.join(upload_dir, att.filename)
                    try:
                        if os.path.exists(disk_path):
                            os.remove(disk_path)
                    except OSError:
                        app.logger.warning('Could not remove attachment file: %s', disk_path)
                    db.session.delete(att)
                # Flush attachment deletes before message deletes (FK: attachments → messages)
                db.session.flush()
                for msg in ticket.messages.all():
                    db.session.delete(msg)
                for ev in ticket.events.all():
                    db.session.delete(ev)
                if ticket.assignment:
                    db.session.delete(ticket.assignment)
                InboundMail.query.filter_by(ticket_id=ticket.id).update({'ticket_id': None})
                db.session.delete(ticket)
                stats['tickets'] += 1
                # Remove the upload directory if now empty
                try:
                    if os.path.isdir(upload_dir) and not os.listdir(upload_dir):
                        os.rmdir(upload_dir)
                except OSError:
                    pass

        if revert_contacts:
            for cust in Contact.query.filter_by(mantis_imported=True).all():
                core._delete_contact_record(cust)
                stats['contacts'] += 1

        if revert_employees:
            for emp in Employee.query.filter_by(mantis_imported=True).all():
                core._delete_employee_record(emp)
                stats['employees'] += 1

        db.session.commit()

        parts = []
        if stats['tickets']:   parts.append(_('%(n)d ticket(s) deleted',   n=stats['tickets']))
        if stats['contacts']: parts.append(_('%(n)d contact(s) deleted', n=stats['contacts']))
        if stats['employees']: parts.append(_('%(n)d employee(s) deleted', n=stats['employees']))
        flash(_('Revert complete: %(details)s.', details=', '.join(parts) or _('nothing to do')), 'success')

    except Exception as e:
        db.session.rollback()
        app.logger.exception('MantisBT revert failed')
        flash(_('Revert failed: %(error)s', error=str(e)), 'danger')

    return redirect(url_for('admin_mantis_sync'))
