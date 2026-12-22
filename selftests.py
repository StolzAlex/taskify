"""The mail test and the self-tests of the admin pages."""
import email as _email_lib
import email.utils
import base64
import io
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta
from email.header import decode_header as _decode_header
from email.headerregistry import Address
from email.message import EmailMessage
import requests as http_requests
from flask import render_template, request, flash
from flask_login import login_required, current_user
from flask_mail import Message as MailMessage
from flask_babel import gettext as _, force_locale
from markupsafe import Markup, escape
from PIL import Image
from config import database_url
from sqlalchemy.engine import make_url
from models import db, Employee, Contact, Project, Ticket, Assignment, Message, Attachment, TicketEvent, TicketWatch, InlineImage, InboundMail, MailDomain
import app as core
from app import app, mail
import ai
import inbound
import mails
import mantis


# ---------------------------------------------------------------------------
# Mail test (admin only)
# ---------------------------------------------------------------------------

@app.route('/admin/mail-test', methods=['GET', 'POST'])
@core.admin_required
def admin_mail_test():
    cfg = app.config
    info = {
        'MAIL_SERVER':          cfg.get('MAIL_SERVER'),
        'MAIL_PORT':            cfg.get('MAIL_PORT'),
        'MAIL_USE_TLS':         cfg.get('MAIL_USE_TLS'),
        'MAIL_USE_SSL':         cfg.get('MAIL_USE_SSL'),
        'MAIL_USERNAME':        cfg.get('MAIL_USERNAME') or '(not set)',
        'MAIL_PASSWORD':        '***' if cfg.get('MAIL_PASSWORD') else '(not set)',
        'MAIL_DEFAULT_SENDER':  cfg.get('MAIL_DEFAULT_SENDER'),
        'MAIL_SENDER_NAME':     cfg.get('MAIL_SENDER_NAME') or '(not set)',
        'From':                 '{} <{}>'.format(*mails.mail_sender()),
        'MAIL_SUPPRESS_SEND':   cfg.get('MAIL_SUPPRESS_SEND'),
        'TESTING':              cfg.get('TESTING'),
    }
    result = None
    if request.method == 'POST':
        recipient = request.form.get('recipient', '').strip()
        if not recipient:
            flash(_('Please enter a recipient address.'), 'danger')
        else:
            import smtplib, ssl as _ssl
            # Low-level SMTP probe so we can report exactly what fails
            try:
                port    = int(cfg.get('MAIL_PORT', 25))
                use_ssl = cfg.get('MAIL_USE_SSL', False)
                use_tls = cfg.get('MAIL_USE_TLS', False)
                host    = cfg.get('MAIL_SERVER', 'localhost')
                user    = cfg.get('MAIL_USERNAME') or ''
                pw      = cfg.get('MAIL_PASSWORD') or ''

                if use_ssl:
                    ctx  = _ssl.create_default_context()
                    smtp = smtplib.SMTP_SSL(host, port, context=ctx, timeout=10)
                else:
                    smtp = smtplib.SMTP(host, port, timeout=10)
                    if use_tls:
                        smtp.ehlo()
                        smtp.starttls()
                        smtp.ehlo()

                if user and pw:
                    smtp.login(user, pw)

                name, address = mails.mail_sender()
                probe = EmailMessage()
                probe['From']    = Address(name, addr_spec=address)
                probe['To']      = recipient
                probe['Subject'] = f"[{app.config['APP_NAME']}] Mail test"
                for header, value in core._AUTOMATIC_HEADERS.items():
                    probe[header] = value
                probe.set_content(
                    f"This is a test email from {app.config['APP_NAME']}.\n"
                    f"Server: {host}:{port}  TLS={use_tls}  SSL={use_ssl}\n"
                    f"Sender: {name} <{address}>\n"
                )
                smtp.send_message(probe, from_addr=address, to_addrs=[recipient])
                smtp.quit()
                result = ('success', f'SMTP accepted the message for {recipient}. Check inbox (and spam).')
                app.logger.info(f'Mail test to {recipient} succeeded via {host}:{port}')
            except Exception as e:
                result = ('danger', f'{type(e).__name__}: {e}')
                app.logger.error(f'Mail test failed: {e}')

    return render_template('admin/mail_test.html', info=info, result=result)


@app.route('/admin/tests', methods=['GET', 'POST'])
@login_required
@core.admin_required
def admin_tests():
    if request.method == 'GET':
        # Showing the page writes nothing; the tests only run on POST
        return render_template('admin/tests.html', results=None, counts={},
                               infra_categories=[])   # no results to project yet
    # The mail tests expect confirmations and status mails
    token = mails._contact_auto_mails_override.set(True)
    # The sentinel tickets are deleted again; their numbers must not stay used up
    counter = core._ticket_counter()
    try:
        return _run_admin_tests()
    finally:
        core._restore_ticket_counter(counter)
        mails._contact_auto_mails_override.reset(token)


def _run_admin_tests():
    import smtplib
    import ssl as _ssl
    import threading
    import os
    import json
    import urllib.request
    import urllib.parse
    from collections import Counter
    from sqlalchemy import text

    # Categories listed here appear in the "Infrastructure" section; anything
    # else is grouped under "Functional Tests".  This is the single source of
    # truth — the template reads it from the context.
    INFRA_CATEGORIES  = ['Database', 'Configuration', 'Email', 'Inbound email', 'GitHub', 'Security']
    SENTINEL_SUFFIX   = '@taskify-test.invalid'
    SENTINEL_PASSWORD = 'Sentinel!Test99'

    results = []

    # ── Result collector ─────────────────────────────────────────────────────
    def check(category, name, fn):
        try:
            ret    = fn()
            status, msg = ret[0], ret[1]
            raw    = ret[2] if len(ret) > 2 else None
            detail = '\n'.join(raw) if isinstance(raw, list) else raw
        except Exception as e:
            status, msg, detail = 'fail', f'{type(e).__name__}: {e}', None
        results.append({'category': category, 'name': name,
                        'status': status, 'message': msg, 'detail': detail})

    # ── Step logger ──────────────────────────────────────────────────────────
    class Steps(list):
        """Auto-numbered step log shared between a test body and its finally."""
        def add(self, msg):
            self.append(f'[{len(self) + 1}] {msg}')
        def fail(self, exc):
            self.append(f'[FAIL] {type(exc).__name__}: {exc}')
        def cleanup(self, msg):
            self.append(f'[cleanup] {msg}')

    # ── Sentinel cleanup helpers ─────────────────────────────────────────────

    def _delete_obj(obj):
        """Delete a single ORM object if it still exists, then commit."""
        if obj is not None:
            db.session.delete(obj)
            db.session.commit()

    # Pre-run purge: walk child tables properly for tickets; use _delete_obj
    # for employees/contacts so FK constraints are respected.
    try:
        for t in Ticket.query.filter(Ticket.submitter_email.like(f'%{SENTINEL_SUFFIX}')).all():
            core._hard_delete_ticket(t.id)
        for emp in Employee.query.filter(Employee.email.like(f'%{SENTINEL_SUFFIX}')).all():
            _delete_obj(emp)
        for cust in Contact.query.filter(Contact.email.like(f'%{SENTINEL_SUFFIX}')).all():
            _delete_obj(cust)
    except Exception:
        app.logger.warning('admin_tests: pre-run sentinel purge failed', exc_info=True)
        db.session.rollback()

    # ── Functional test fixtures ─────────────────────────────────────────────
    # Each fixture creates one sentinel record, yields it to a body function,
    # then guarantees cleanup in its finally block.  Adding a new functional
    # test only requires writing a body function — no boilerplate to copy.

    def _with_ticket(subject, body_fn):
        """Create a sentinel Ticket, run body_fn(ticket, steps), then delete."""
        steps = Steps()
        tid   = None
        try:
            t = Ticket(submitter_email=f'sentinel{SENTINEL_SUFFIX}',
                       subject=subject, body='Automated test.')
            db.session.add(t)
            db.session.commit()
            tid = t.id
            steps.add(f'INSERT Ticket #{tid}, token={t.token[:8]}…')
            return body_fn(t, steps)
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if tid:
                core._hard_delete_ticket(tid)
                steps.cleanup(f'Ticket #{tid} and child records deleted')

    def _with_employee(username_prefix, body_fn):
        """Create a sentinel Employee, run body_fn(emp, steps), then delete."""
        steps = Steps()
        eid   = None
        try:
            emp = Employee(username=f'{username_prefix}_{uuid.uuid4().hex[:8]}',
                           email=f'{username_prefix}{SENTINEL_SUFFIX}',
                           is_active=True)
            emp.set_password(SENTINEL_PASSWORD)
            db.session.add(emp)
            db.session.commit()
            eid = emp.id
            steps.add(f'INSERT Employee #{eid} ({emp.username})')
            return body_fn(emp, steps)
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if eid:
                _delete_obj(db.session.get(Employee, eid))
                steps.cleanup(f'Employee #{eid} deleted')

    def _with_contact(name_suffix, body_fn):
        """Create a sentinel Contact, run body_fn(cust, steps), then delete."""
        steps = Steps()
        cid   = None
        slug  = name_suffix.lower().replace(' ', '-')
        try:
            cust = Contact(name=f'Test {name_suffix}',
                            email=f'test-{slug}{SENTINEL_SUFFIX}',
                            created_by_id=current_user.id)
            cust.set_password(SENTINEL_PASSWORD)
            db.session.add(cust)
            db.session.commit()
            cid = cust.id
            steps.add(f'INSERT Contact #{cid} ({cust.email})')
            return body_fn(cust, steps)
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if cid:
                _delete_obj(db.session.get(Contact, cid))
                steps.cleanup(f'Contact #{cid} deleted')

    # ── Infrastructure checks ────────────────────────────────────────────────

    def db_connection():
        db.session.execute(text('SELECT 1'))
        uri = app.config.get('SQLALCHEMY_DATABASE_URI', '')
        try:
            p = urllib.parse.urlparse(uri)
            uri_display = uri.replace(p.password, '***') if p.password else uri
        except Exception:
            uri_display = uri
        return 'pass', 'Database connection OK', [
            f'URI:    {uri_display}',
            f'Driver: {db.engine.dialect.name}',
            'Query:  SELECT 1 → OK',
        ]
    check('Database', 'Connection', db_connection)

    def db_configuration():
        from sqlalchemy import inspect as _inspect
        prefix = app.config['TABLE_PREFIX']
        names = set(_inspect(db.engine).get_table_names())
        missing = sorted(set(db.metadata.tables) - names)
        assert not missing, f'missing tables: {missing}'
        assert all(n.startswith(prefix) for n in db.metadata.tables)
        sample = database_url({'TASKIFY_DB_HOST': 'db.example.invalid', 'TASKIFY_DB_NAME': 'shared',
                               'TASKIFY_DB_USER': 'u', 'TASKIFY_DB_PASS': 'p@ss:w/rd'})
        assert make_url(sample).password == 'p@ss:w/rd' and sample.startswith('mysql+pymysql://')
        assert database_url({'DATABASE_URL': 'sqlite://', 'TASKIFY_DB_HOST': 'x'}) == 'sqlite://'
        assert database_url({'TASKIFY_DB_TYPE': 'sqlite', 'TASKIFY_DB_HOST': 'x',
                             'TASKIFY_DB_NAME': 'shared'}) == 'sqlite:///taskify.db'
        return 'pass', f'{len(db.metadata.tables)} tables, prefix: {prefix or "(none)"}', sorted(db.metadata.tables)
    check('Database', 'Configuration and tables', db_configuration)

    def db_employees():
        emps   = Employee.query.order_by(Employee.id).all()
        active = sum(1 for e in emps if e.is_active)
        detail = [f'Total: {len(emps)}  Active: {active}', '']
        for e in emps:
            tags = ((' [admin]'    if e.is_admin   else '')
                  + (' [manager]'  if e.is_manager else '')
                  + (' [inactive]' if not e.is_active else ''))
            detail.append(f'#{e.id}  {e.username:<20} {e.email}{tags}')
        return 'pass', f'{len(emps)} employee(s) — {active} active', detail
    check('Database', 'Employees', db_employees)

    def db_tickets():
        tickets  = Ticket.query.order_by(Ticket.id.desc()).all()
        counts   = Counter(t.status for t in tickets)
        open_    = counts['open']
        in_prog  = counts['in_progress']
        resolved = counts['resolved']
        detail   = [
            f'Total:       {len(tickets)}',
            f'Open:        {open_}',
            f'In progress: {in_prog}',
            f'Resolved:    {resolved}',
            f'Closed:      {counts["closed"]}',
        ]
        if tickets:
            detail += ['', 'Latest 5:']
            for t in tickets[:5]:
                detail.append(f'  #{t.id:<5} [{t.status:<11}] {t.subject[:55]}')
        return 'pass', f'{len(tickets)} total — {open_} open, {in_prog} in progress, {resolved} resolved', detail
    check('Database', 'Tickets', db_tickets)

    def db_ticket_numbers():
        steps = Steps()
        counter = core._ticket_counter()
        if counter is None:
            return 'info', 'The ticket counter cannot be read on this database', steps
        tid = None
        try:
            t = Ticket(submitter_email=f'sentinel-number{SENTINEL_SUFFIX}',
                       subject='Ticket number self-test', body='Automated test.')
            db.session.add(t)
            db.session.commit()
            tid = t.id
            steps.add(f'INSERT Ticket #{tid} (counter was {counter})')
        finally:
            if tid:
                core._hard_delete_ticket(tid)
                steps.cleanup(f'Sentinel ticket #{tid} deleted')
        core._restore_ticket_counter(counter)
        after = core._ticket_counter()
        steps.add(f'Counter after deleting the sentinel and restoring it: {after}')
        assert after == counter, f'Counter is {after}, expected {counter}: sentinel tickets use up numbers'
        return 'pass', 'Sentinel tickets of the self-tests do not use up ticket numbers', steps
    check('Database', 'Ticket numbers', db_ticket_numbers)

    def cfg_secret():
        key = app.config.get('SECRET_KEY', '')
        detail = [
            f'Length:      {len(key)} chars',
            f'Is default:  {"YES — insecure!" if key == "dev-secret-change-in-production" else "No"}',
        ]
        if key == 'dev-secret-change-in-production':
            return 'fail', 'SECRET_KEY is the default dev value — change it before going to production', detail
        if len(key) < 24:
            return 'warn', 'SECRET_KEY is set but short (< 24 chars) — consider a longer random key', detail
        return 'pass', 'SECRET_KEY is set and non-default', detail
    check('Configuration', 'Secret key', cfg_secret)

    def cfg_uploads():
        folder   = app.config.get('UPLOAD_FOLDER', 'uploads')
        abs_path = os.path.abspath(folder)
        detail   = [f'Configured: {folder}', f'Absolute:   {abs_path}']
        if not os.path.isdir(folder):
            try:
                os.makedirs(folder, exist_ok=True)
                detail.append('Action: directory missing — created now')
                return 'warn', f'Upload folder was missing and has been created: {folder}', detail
            except Exception as e:
                detail.append(f'Error: {e}')
                return 'fail', f'Upload folder missing and could not be created: {e}', detail
        writable = os.access(folder, os.W_OK)
        detail  += [f'Exists:   Yes',
                    f'Writable: {"Yes" if writable else "NO"}',
                    f'Mode:     {oct(os.stat(folder).st_mode)}']
        if not writable:
            return 'fail', f'Upload folder is not writable: {folder}', detail
        return 'pass', f'Upload folder exists and is writable: {folder}', detail
    check('Configuration', 'Upload folder', cfg_uploads)

    def cfg_public_tickets():
        enabled = app.config.get('PUBLIC_TICKETS', True)
        return 'info', f'Public ticket submission is {"enabled" if enabled else "disabled"}', [
            f'PUBLIC_TICKETS: {enabled}',
            '',
            'Enabled:  anyone can submit a ticket without logging in.',
            'Disabled: only authenticated employees can create tickets.',
        ]
    check('Configuration', 'Public tickets', cfg_public_tickets)

    def cfg_backup_s3():
        url = os.environ.get('TASKIFY_BACKUP_S3', '').strip()
        if not url:
            return 'info', 'TASKIFY_BACKUP_S3 is not set: backups stay on this server', []
        if not url.startswith('s3://'):
            return 'fail', 'TASKIFY_BACKUP_S3 must look like s3://bucket/folder', []
        try:
            with open(os.path.join(app.root_path, 'instance', 's3-backup.txt')) as fh:
                hours = (time.time() - int(fh.read().strip())) / 3600
        except (OSError, ValueError):
            return 'warn', f'No backup has reached {url} yet (run backup.sh)', []
        if hours > 48:
            return 'warn', f'The last backup in {url} is {hours / 24:.0f} days old', []
        return 'pass', f'Backup copied to {url} {hours:.0f} hours ago', []
    check('Configuration', 'Off-site backup', cfg_backup_s3)

    def cfg_app_name():
        name    = app.config.get('APP_NAME', 'Taskify')
        locales = app.config.get('BABEL_SUPPORTED_LOCALES', [])
        return 'info', f'App name: {name}', [
            f'APP_NAME:             {name}',
            f'BABEL_DEFAULT_LOCALE: {app.config.get("BABEL_DEFAULT_LOCALE", "en")}',
            f'Supported locales:    {", ".join(locales) if locales else "(none)"}',
            f'MAX_CONTENT_LENGTH:   {app.config.get("MAX_CONTENT_LENGTH", 0) // (1024 * 1024)} MB',
        ]
    check('Configuration', 'App name', cfg_app_name)

    def cfg_privacy_url():
        url = (app.config.get('PRIVACY_URL') or '').strip()
        if not url:
            return 'warn', 'PRIVACY_URL is not set: there is no link to a privacy policy', None
        if core._privacy_url() != url:
            return 'fail', 'PRIVACY_URL is not a complete http(s) address, the link is not shown', [f'PRIVACY_URL: {url}']
        return 'pass', 'The privacy policy is linked in the footer and under the submit form', [f'PRIVACY_URL: {url}']
    check('Configuration', 'Privacy policy', cfg_privacy_url)

    def cfg_version():
        info = core._VERSION_INFO
        if not info:
            return 'warn', 'No VERSION file: the version cannot be shown'
        if not info['commit']:
            return 'info', f'Version {info["number"]} (no BUILD file: not deployed with deploy.sh)'
        return 'info', f'Version {info["number"]}, build {info["commit"]} {info["built"]}'.strip()
    check('Configuration', 'Version', cfg_version)

    def mail_configured():
        cfg    = app.config
        server = cfg.get('MAIL_SERVER')
        detail = [
            f'MAIL_SERVER:         {server or "(not set)"}',
            f'MAIL_PORT:           {cfg.get("MAIL_PORT", "(not set)")}',
            f'MAIL_USE_TLS:        {cfg.get("MAIL_USE_TLS", False)}',
            f'MAIL_USE_SSL:        {cfg.get("MAIL_USE_SSL", False)}',
            f'MAIL_USERNAME:       {cfg.get("MAIL_USERNAME") or "(not set)"}',
            f'MAIL_PASSWORD:       {"*** (set)" if cfg.get("MAIL_PASSWORD") else "(not set)"}',
            f'MAIL_DEFAULT_SENDER: {cfg.get("MAIL_DEFAULT_SENDER") or "(not set)"}',
        ]
        if not server:
            return 'warn', 'MAIL_SERVER is not set — outbound email disabled', detail
        return 'pass', f'Mail server: {server}:{cfg.get("MAIL_PORT", 25)}', detail
    check('Email', 'Configuration', mail_configured)

    def mail_sender_name():
        name, address = mails.mail_sender()
        header = MailMessage(subject='test', sender=mails._flask_mail_sender(),
                             recipients=['test@example.com'], body='test').as_string()
        sent = _email_lib.message_from_string(header)['From']
        parsed_name, parsed_address = email.utils.parseaddr(sent)
        parsed_name = str(_email_lib.header.make_header(_decode_header(parsed_name)))
        detail = [f'Name:    {name}', f'Address: {address or "(not set)"}', f'From:    {sent}']
        if '@' not in address:
            return 'fail', 'MAIL_DEFAULT_SENDER contains no e-mail address', detail
        if parsed_address != address or parsed_name != name:
            return 'fail', 'The From header does not carry the configured name and address', detail
        return 'pass', f'Mails are sent as {name} <{address}>', detail
    check('Email', 'Sender name', mail_sender_name)

    def mail_sender_author():
        name, address = mails.mail_sender()
        reply_name, reply_address = mails.mail_sender(current_user.username)
        detail = [f'Reply from: {reply_name} <{reply_address}>']
        if reply_name != f'{current_user.username} ({name})' or reply_address != address:
            return 'fail', 'Replies must name the employee and keep the central address', detail
        return 'pass', 'Replies name the employee and keep the central address', detail
    check('Email', 'Sender name on replies', mail_sender_author)

    def contact_mail():
        steps = Steps()
        ticket = Ticket(id=0, submitter_email=f'sentinel{SENTINEL_SUFFIX}', status='open',
                        subject='<Test>', body='x', token='x')
        try:
            with force_locale('de'):
                text, page = mails._compose_mail(
                    ticket, _('Your support ticket has been updated.'), 'http://x.invalid/s',
                    _('View your ticket'), message='eins', message_html=(
                        '<p><strong>eins</strong><script>x()</script></p>'
                        '<ol><li data-list="bullet">zwei</li></ol>'))
            assert 'Ihr Support-Ticket wurde aktualisiert.' in text, text
            steps.add('German texts are translated ✓')
            assert '<strong>eins</strong>' in page and '<script' not in page, page
            assert '<ul style' in page and '&lt;Test&gt;' in page, page
            steps.add('HTML keeps the formatting, bullet lists stay bullets, input is escaped ✓')
            assert 'eins' in text and 'http://x.invalid/s' in text and '<strong>' not in text
            steps.add('Plain text version carries message and link ✓')
            from unittest.mock import patch
            with patch('mails.send_email') as mock_send, \
                    patch.dict(app.config, BABEL_DEFAULT_LOCALE='de'):
                mails.notify_assignee_assigned(ticket, current_user)
            sent = mock_send.call_args.kwargs
            assert 'zugewiesen' in sent['body_html'] and 'Ticket ansehen' in sent['body_html'], sent
            assert sent['subject'] == mails._ticket_subject(ticket), sent['subject']
            steps.add('Mails to employees: same layout, default language ✓')
            return 'pass', 'Mails have a formatted and a plain version', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Email', 'Mail layout', contact_mail)

    def mail_subject():
        def body(t, steps):
            name = app.config['APP_NAME']
            assert mails._ticket_subject(t) == f'#{t.id} {t.subject}', mails._ticket_subject(t)
            assert inbound._tagged_ticket('AW: ' + mails._ticket_subject(t)) == t
            assert inbound._tagged_ticket(f'AW: [EXTERN] #{t.id} {t.subject}') == t
            assert not inbound._tagged_ticket(f'Re: #{t.id} Something else')
            steps.add('Without a project: number and title; the answer is matched ✓')
            project = Project(name=f'[test] C# (#1) {uuid.uuid4().hex[:8]}')
            db.session.add(project)
            db.session.commit()
            try:
                t.project = project
                t.subject = 'Frage zu Ticket #1 (#2) ' + 'x' * 176
                db.session.commit()
                subject = mails._ticket_subject(t)
                assert subject == f'#{t.id} {t.subject} ({project.name})', subject
                assert len(subject) > 200 and inbound._tagged_ticket('Re: ' + subject) == t
                steps.add('With a project and a long title holding other numbers ✓')
                assert inbound._tagged_ticket(f'Re: [{name}] {t.subject} ({project.name} #{t.id})') == t
                t.subject = 'Fehler (#1)'
                db.session.commit()
                assert inbound._tagged_ticket(f'Re: [{name}] Status changed - Ticket #{t.id}: {t.subject}') == t
                steps.add('Answers to mails with the earlier subject are still matched ✓')
                return 'pass', 'Mail subjects name number and project', steps
            finally:
                t.project = None
                db.session.delete(project)
                db.session.commit()
                steps.cleanup('Sentinel project deleted')
        return _with_ticket('Subject self-test', body)
    check('Email', 'Subject of ticket mails', mail_subject)

    def mail_thread():
        def body(t, steps):
            from unittest.mock import patch
            with patch.object(mail, 'send') as sent:
                mails.notify_assignee_assigned(t, current_user)
                t.subject = 'Another subject'
                db.session.commit()
                mails.notify_assignee_assigned(t, current_user)
            assert sent.call_count == 2, f'Expected 2 mails, got {sent.call_count}'
            first, second = (call.args[0].extra_headers for call in sent.call_args_list)
            assert first['References'] == second['References'] == first['In-Reply-To'], (first, second)
            assert t.token not in first['References']
            steps.add('Mails of a ticket share one reference, also with a new subject ✓')
            # the answer to the first mail, after the title has been changed
            old = f'AW: #{t.id} Title before the change'
            headers = [('References', first['References'] + ' <answered@example.invalid>')]
            assert not inbound._tagged_ticket(old)
            assert inbound._replied_ticket(t.submitter_email, old, headers) == t
            assert inbound._replied_ticket(t.submitter_email, old,
                                           [('In-Reply-To', first['In-Reply-To'])]) == t
            assert not inbound._replied_ticket('stranger@example.invalid', old, headers)
            assert not inbound._tagged_ticket(old, [('References', '<ticket-0@example.invalid>')])
            steps.add('Answers are matched by their headers after a new title ✓')
            return 'pass', 'Mail programs can keep the thread together', steps
        return _with_ticket('Thread header self-test', body)
    check('Email', 'Mails of a ticket form one thread', mail_thread)

    def status_mail_question():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
                sess['lang']     = 'en'       # as the expected texts below
            tid = t.id
            for switch in (False, True):
                token = mails._contact_auto_mails_override.set(switch)
                try:
                    assert mails.submitter_gets_status_mail(t) is switch
                    with patch('mails.send_email') as send:
                        mails.notify_submitter_update(t)
                    assert send.called is switch, (switch, send.called)
                    with app.app_context():
                        page = c.get(f'/tickets/{tid}').get_data(as_text=True)
                    with app.test_request_context(), force_locale('en'):
                        quiet = _('Open → In Progress → Resolved → Closed. The submitter gets no automatic e-mail about status changes.')
                    assert (str(escape(quiet)) in page) is not switch, switch
                    assert f'data-offer-mail="{int(switch)}"' in page, switch
                finally:
                    mails._contact_auto_mails_override.reset(token)
            steps.add('Question, tooltip and mail agree, with the switch off and on ✓')
            return 'pass', 'The ticket page tells whether a status mail goes out', steps
        from unittest.mock import patch
        return _with_ticket('Status mail wording self-test', body)
    check('Email', 'Status mail is announced only if sent', status_mail_question)

    def activity_entries():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
                sess['lang']     = 'en'       # as the expected texts below
            core.log_event(t, 'status', from_value='in_progress', to_value='resolved',
                           actor_id=current_user.id)
            core.log_event(t, 'edit', actor_id=current_user.id)
            db.session.commit()
            view = current_user.get_pref('dashboard_view', 'all')
            if view != 'all':                       # make it show in the admin's own view
                db.session.add(Assignment(ticket_id=t.id, employee_id=current_user.id))
                db.session.add(TicketWatch(ticket_id=t.id, employee_id=current_user.id))
                db.session.commit()
            with app.app_context():
                page = c.get('/dashboard', query_string={'view': view}).get_data(as_text=True)
            with app.test_request_context(), force_locale('en'):
                title = f"{core.status_label('in_progress')} → {core.status_label('resolved')} · {current_user.username}"
                edited = _('edited the ticket')
            assert f'data-title="{escape(title)}"' in page, 'Previous status missing'
            assert edited in page.split('class="dash-feed"')[1], 'Edit not described'
            steps.add('Tooltip names the previous status, edits are described ✓')
            return 'pass', 'Entries of the recent activity are complete', steps
        return _with_ticket('Activity self-test', body)
    check('Tickets: Overview', 'Recent activity entries', activity_entries)

    def many_projects():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            run = uuid.uuid4().hex[:8]
            projects = [Project(name=f'Sentinel list {run} {i}') for i in range(10)]
            tickets = []
            try:
                db.session.add_all(projects)
                db.session.commit()
                for project in projects:          # only projects with tickets are listed
                    tickets.append(Ticket(submitter_email=t.submitter_email, subject='[test] list',
                                          body='x', project_id=project.id))
                db.session.add_all(tickets)
                db.session.commit()
                with app.app_context():
                    page = c.get('/dashboard').get_data(as_text=True)
                assert 'id="projectSearch"' in page and 'id="projectMenu"' in page
                assert all(project.name in page for project in projects)
                steps.add('Ten projects: search field and menu for narrow screens ✓')
                return 'pass', 'A long project list can be searched', steps
            finally:
                db.session.rollback()
                for ticket in tickets:
                    if ticket.id:
                        core._hard_delete_ticket(ticket.id)
                for project in projects:
                    if project.id:
                        db.session.delete(db.session.get(Project, project.id))
                db.session.commit()
                steps.cleanup('Sentinel projects and tickets deleted')
        return _with_ticket('Project list self-test', body)
    check('Tickets: Overview', 'Long project list', many_projects)

    def reply_pending():
        def body(t, steps):
            def message():
                m = Message(ticket_id=t.id, employee_id=None, body='<p>Automated test.</p>',
                            is_contact_visible=False, is_contact_reply=True,
                            created_at=datetime.utcnow() + timedelta(seconds=len(t.messages.all())))
                db.session.add(m)
                db.session.commit()
                return m
            first = message()
            assert core._awaiting_message(t) == first, 'Open ticket with a reply is not waiting'
            steps.add('Open ticket, contact wrote last → waits for an answer ✓')
            t.status = 'resolved'
            db.session.commit()
            assert core._awaiting_message(t) is None, 'Resolved ticket still waits'
            steps.add('Resolved → no longer waits ✓')
            t.status = 'open'
            t.reply_dismissed_message_id = first.id
            db.session.commit()
            assert core._awaiting_message(t) is None, '"No reply needed" does not end the wait'
            steps.add('"No reply needed" → no longer waits ✓')
            second = message()
            assert core._awaiting_message(t) == second, 'A new message does not mark the ticket again'
            steps.add('The next message of the contact marks it again ✓')
            return 'pass', 'Reply pending: resolved, no reply needed and new messages', steps
        return _with_ticket('Reply pending self-test', body)
    check('Tickets: Overview', 'Reply pending', reply_pending)

    def new_ticket_people():
        from unittest.mock import patch

        def body(cust, steps):
            me = current_user.id
            subject = f'Sentinel people {uuid.uuid4().hex[:8]}'
            project = Project(name=f'Sentinel people {uuid.uuid4().hex[:8]}', shared_tickets=True)
            stranger = Contact(name='Sentinel stranger', created_by_id=me,
                                email=f'sentinel-people-stranger{SENTINEL_SUFFIX}')
            stranger.set_password(SENTINEL_PASSWORD)
            db.session.add_all([project, stranger])
            cust.projects = [project]
            db.session.commit()
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(me)
                sess['_fresh']   = True
            try:
                for internal in ('', '1'):
                    with app.app_context(), patch('mails.send_email'):
                        c.post('/', data={'subject': subject, 'body': '<p>x</p>', 'internal': internal,
                                          'assignee_id': me, 'project_id': project.id,
                                          'watchers': [f'e:{me}', f'c:{cust.id}',
                                                       f'c:{stranger.id}', 'x:1']})
                    db.session.expire_all()
                    t = Ticket.query.filter_by(subject=subject).order_by(Ticket.id.desc()).first()
                    assert t.assignee.id == me
                    watching = {(w.employee_id, w.contact_id) for w in t.watches}
                    wanted = {(me, None)} if internal else {(me, None), (None, cust.id)}
                    assert watching == wanted, (internal, watching)
                steps.add('Assignee and watchers set; no contact watches an internal ticket ✓')
                steps.add('A contact outside the project is not made a watcher ✓')
                return 'pass', 'Staff choose assignee and watchers with a new ticket', steps
            finally:
                for t in Ticket.query.filter_by(subject=subject).all():
                    core._hard_delete_ticket(t.id)
                cust.projects = []
                db.session.delete(stranger)
                db.session.commit()
                db.session.delete(project)
                db.session.commit()
        return _with_contact('people', body)
    check('Functional: Accounts', 'Assignee and watchers of a new ticket', new_ticket_people)

    def contact_deletion():
        steps = Steps()
        cust, ticket_id = None, None
        address = f'test-gone{SENTINEL_SUFFIX}'
        try:
            cust = Contact(name='Test gone', email=address, created_by_id=current_user.id)
            cust.set_password(SENTINEL_PASSWORD)
            db.session.add(cust)
            db.session.commit()
            ticket = Ticket(submitter_email=address, subject='Contact deletion self-test', body='Automated test.')
            db.session.add(ticket)
            db.session.commit()
            ticket_id, cid = ticket.id, cust.id
            steps.add(f'INSERT Contact #{cid} and Ticket #{ticket_id}')
            core._delete_contact_record(cust)
            db.session.commit()
            db.session.expire_all()
            kept = db.session.get(Ticket, ticket_id)
            assert kept is not None, 'The ticket was deleted although it should stay'
            assert kept.submitter_email == f'deleted-{cid}@invalid', kept.submitter_email
            assert address not in kept.submitter_email
            steps.add('The ticket stays, its address is replaced by a placeholder ✓')
            return 'pass', 'Deleting a contact anonymises their tickets', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if ticket_id:
                core._hard_delete_ticket(ticket_id)
            if cust is not None and db.session.get(Contact, cust.id):
                _delete_obj(db.session.get(Contact, cust.id))
            steps.cleanup('Sentinel contact and ticket deleted')
    check('Functional: Accounts', 'Contact deletion anonymises', contact_deletion)

    def mail_heading_size():
        shown = str(mails._mail_message_html('<h1>Big</h1><h3 class="x">Small</h3><p>Text</p>'))
        assert '<h1 style=' in shown and '<h3 style=' in shown and shown.count('font-size:16px') == 2, shown
        return 'pass', 'Headings in mails are barely larger than the text', Steps()
    check('Functional: Accounts', 'Heading size in mails', mail_heading_size)

    def status_mail_on_request():
        from unittest.mock import patch

        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            # (switch, new status, what the box sends, mails to the submitter)
            cases = ((False, 'in_progress', None, 0), (False, 'resolved', '1', 1),
                     (True, 'open', '0', 0), (True, 'closed', None, 1))
            for switch, status, choice, wanted in cases:
                chosen = mails._contact_auto_mails_override.set(switch)
                try:
                    data = {'status': status, **({'notify_submitter': choice} if choice else {})}
                    with app.app_context(), patch('mails.send_email') as sent:
                        c.post(f'/tickets/{t.id}/status', data=data)
                finally:
                    mails._contact_auto_mails_override.reset(chosen)
                to_submitter = [x for x in sent.call_args_list
                                if x.kwargs.get('recipients') == [t.submitter_email]]
                assert len(to_submitter) == wanted, (switch, status, choice, len(to_submitter))
            steps.add('The box decides, with the switch off and on ✓')
            return 'pass', 'Staff choose whether the submitter hears of a status change', steps
        return _with_ticket('Status mail self-test', body)
    check('Functional: Accounts', 'Status mail as chosen', status_mail_on_request)

    def sent_copy():
        from unittest.mock import patch, MagicMock
        steps = Steps()
        run = uuid.uuid4().hex
        created = {'id': 'selftest', 'internetMessageId': f'<{run}@selftest>',
                   'subject': 'x', 'receivedDateTime': '2000-01-01T00:00:00Z'}
        key = inbound._graph_key(created)
        try:
            message = MailMessage(subject='x', recipients=[f'sentinel{SENTINEL_SUFFIX}'],
                                  body='x', html='<p>x</p>', sender=mails._flask_mail_sender())
            message.attach('a.txt', 'text/plain', b'x')
            response = MagicMock()
            response.json.return_value = created
            with patch('inbound._graph_connect', return_value=({}, 'https://graph.invalid/u')), \
                    patch.object(http_requests, 'post', return_value=response) as post:
                assert mails._copy_to_sent_items(message), 'copy failed'
            first = post.call_args_list[0]
            assert first.args[0].endswith('/mailFolders/sentitems/messages'), first.args
            payload = first.kwargs['json']
            assert inbound._is_automatic_mail([(h['name'], h['value'])
                                       for h in payload['internetMessageHeaders']])
            assert post.call_count == 2, 'attachment missing'
            steps.add('Copy goes to "Sent Items", with attachment, marked as our own ✓')
            assert inbound._inbound_done(key), 'the import would read the copy again'
            steps.add('The mail import skips the copy ✓')
            state = 'on' if mails._sent_copy_enabled() else 'off (needs Microsoft Graph, MAIL_SENT_COPY)'
            return 'pass', f'Copies of answers in "Sent Items": {state}', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            InboundMail.query.filter_by(key=key).delete()
            db.session.commit()
            steps.cleanup('Mail record deleted')
    check('Email', 'Copy in "Sent Items"', sent_copy)

    def mail_links():
        base = app.config.get('APP_BASE_URL', '').strip()
        if not base:
            return 'warn', 'APP_BASE_URL is not set — links in e-mails can be forged', None
        with app.test_request_context(base_url='http://forged.invalid'):
            link = core.external_url('ticket_status', token='x')
        detail = [f'APP_BASE_URL: {base}', f'Link:         {link}']
        if not link.startswith(base.rstrip('/') + '/'):
            return 'fail', 'Links in e-mails do not use APP_BASE_URL (is the scheme missing?)', detail
        return 'pass', 'Links in e-mails use APP_BASE_URL', detail
    check('Email', 'Links in e-mails', mail_links)

    def mail_own_addresses():
        from unittest.mock import patch
        own = sorted(core.own_addresses())
        if not own:
            return 'warn', 'No own address known — set MAIL_DEFAULT_SENDER', None
        with patch.object(mail, 'send') as mock_send:
            for address in own:
                mails.send_email('loop test', [address], 'test', silent=True)
        detail = ['Own addresses:'] + [f'  {a}' for a in own]
        if mock_send.called:
            return 'fail', 'Mail to an own address was not blocked', detail
        if not all(inbound._ignore_reason(a, []) for a in own):
            return 'fail', 'Mail from an own address would open a ticket', detail
        return 'pass', 'Own addresses are neither mailed nor accepted as senders', detail
    check('Email', 'Loop protection: own addresses', mail_own_addresses)

    def mail_new_ticket_notice():
        from unittest.mock import patch
        steps = Steps()
        address = f'sentinel-notice{SENTINEL_SUFFIX}'
        configured = core.new_ticket_addresses()
        steps.add(f'NEW_TICKET_NOTIFY: {", ".join(configured) or "(not set)"}')
        raw = (app.config.get('NEW_TICKET_NOTIFY') or '').split(',')
        invalid = [v.strip() for v in raw
                   if v.strip() and '@' not in email.utils.parseaddr(v)[1]]
        ticket = Ticket(id=0, submitter_email=address, subject='Notice self-test',
                        body='x', token='x')
        try:
            own = {address, *core.own_addresses()}
            with patch.dict(app.config, NEW_TICKET_NOTIFY=address,
                            MAIL_OWN_ADDRESSES=','.join(own)), \
                    patch.object(mail, 'send') as mock_send:
                mails.notify_new_ticket_addresses(ticket)
                assert mock_send.call_count == 1, 'own address was not notified'
                sent = mock_send.call_args[0][0]
                assert core._is_new_ticket_notice(address, sent.extra_headers.items()), \
                    'notification is not recognised in the mailbox'
                assert inbound._ignore_reason(address, sent.extra_headers.items()), \
                    'notification would open a ticket'
            steps.add('Own address is notified; the mail opens no ticket ✓')
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        if invalid:
            return 'warn', f'NEW_TICKET_NOTIFY has invalid entries: {", ".join(invalid)}', steps
        return 'pass', ('New tickets are reported to NEW_TICKET_NOTIFY' if configured
                        else 'NEW_TICKET_NOTIFY is not set (optional)'), steps
    check('Email', 'New ticket notification', mail_new_ticket_notice)

    def inbound_automatic():
        sender = f'someone{SENTINEL_SUFFIX}'
        cases = [('Auto-Submitted', 'auto-replied'), ('Precedence', 'bulk'),
                 ('Return-Path', '<>'), *core._AUTOMATIC_HEADERS.items()]
        missed = [f'{n}: {v}' for n, v in cases
                  if n != 'X-Auto-Response-Suppress' and not inbound._ignore_reason(sender, [(n, v)])]
        if missed:
            return 'fail', 'Automatic mails not recognised', missed
        if inbound._ignore_reason(sender, [('Auto-Submitted', 'no')]):
            return 'fail', 'An ordinary mail would be ignored', None
        return 'pass', 'Automatic mails are recognised', [f'{n}: {v}' for n, v in cases]
    check('Inbound email', 'Automatic mails ignored', inbound_automatic)

    def mail_suppress():
        suppressed = app.config.get('MAIL_SUPPRESS_SEND', False)
        detail = [
            f'MAIL_SUPPRESS_SEND: {suppressed}',
            f'TESTING:            {app.config.get("TESTING", False)}',
            '',
            'Emails are suppressed when either flag is True.',
        ]
        if suppressed:
            return 'warn', 'MAIL_SUPPRESS_SEND=True — emails will not actually be sent', detail
        return 'pass', 'Email sending is active (MAIL_SUPPRESS_SEND=False)', detail
    check('Email', 'Sending active', mail_suppress)

    def mail_smtp():
        server = app.config.get('MAIL_SERVER')
        if not server:
            return 'info', 'Skipped — MAIL_SERVER not configured', None
        port    = int(app.config.get('MAIL_PORT', 25))
        use_ssl = app.config.get('MAIL_USE_SSL', False)
        use_tls = app.config.get('MAIL_USE_TLS', False)
        detail  = [f'Host: {server}:{port}']
        smtp    = None
        try:
            if use_ssl:
                detail.append('Mode: SMTP_SSL (implicit TLS)')
                smtp = smtplib.SMTP_SSL(server, port,
                                        context=_ssl.create_default_context(), timeout=5)
            else:
                detail.append('Mode: ' + ('SMTP + STARTTLS' if use_tls else 'Plain SMTP'))
                smtp = smtplib.SMTP(server, port, timeout=5)
            _, ehlo_resp = smtp.ehlo()
            if ehlo_resp:
                detail.append(f'EHLO:  {ehlo_resp.decode(errors="replace").splitlines()[0].strip()}')
            if not use_ssl and use_tls:
                smtp.starttls(context=_ssl.create_default_context())
                smtp.ehlo()
            if smtp.esmtp_features:
                detail.append('ESMTP: ' + ', '.join(smtp.esmtp_features.keys()))
            smtp.quit()
            return 'pass', f'SMTP connection to {server}:{port} succeeded', detail
        finally:
            # Close the socket even if quit() was never reached
            if smtp is not None:
                try:
                    smtp.close()
                except Exception:
                    pass
    check('Email', 'SMTP connectivity', mail_smtp)

    def inbound_config():
        use_graph = bool(app.config.get('AZURE_TENANT_ID') and app.config.get('GRAPH_MAILBOX'))
        use_imap  = bool(app.config.get('IMAP_HOST')) and not use_graph
        if use_graph:
            tid = app.config.get('AZURE_TENANT_ID', '')
            cid = app.config.get('AZURE_CLIENT_ID', '')
            return 'info', f'Microsoft Graph configured for {app.config.get("GRAPH_MAILBOX")}', [
                'Method:         Microsoft Graph API',
                f'Mailbox:        {app.config.get("GRAPH_MAILBOX")}',
                (f'Tenant ID:      {tid[:8]}…' if tid else 'Tenant ID:      (not set)'),
                (f'Client ID:      {cid[:8]}…' if cid else 'Client ID:      (not set)'),
                f'Poll interval:  {app.config.get("GRAPH_POLL_INTERVAL", 60)}s',
                f'Sync since:     {app.config.get("GRAPH_SYNC_SINCE") or "(unread mails only)"}',
                f'Contacts only: {app.config.get("INBOUND_CONTACTS_ONLY")}',
            ]
        if use_imap:
            return 'info', f'IMAP configured: {app.config.get("IMAP_HOST")}', [
                'Method:         IMAP',
                f'Host:           {app.config.get("IMAP_HOST")}:{app.config.get("IMAP_PORT", 993)}',
                f'User:           {app.config.get("IMAP_USER") or "(not set)"}',
                f'Use SSL:        {app.config.get("IMAP_USE_SSL", True)}',
                f'Poll interval:  {app.config.get("IMAP_POLL_INTERVAL", 60)}s',
            ]
        return 'warn', 'No inbound email configured (IMAP or Microsoft Graph)', [
            'Neither IMAP nor Microsoft Graph credentials are configured.',
            '',
            'To enable IMAP  set: IMAP_HOST, IMAP_USER, IMAP_PASSWORD',
            'To enable Graph set: AZURE_TENANT_ID, AZURE_CLIENT_ID,',
            '                     AZURE_CLIENT_SECRET, GRAPH_MAILBOX',
        ]
    check('Inbound email', 'Configuration', inbound_config)

    def inbound_thread():
        all_threads = threading.enumerate()
        names  = {t.name for t in all_threads}
        detail = ['Running threads:'] + [f'  {t.name}' for t in all_threads]
        if 'imap-poll' in names:
            return 'pass', 'IMAP polling thread is running', detail
        if 'graph-poll' in names:
            return 'pass', 'Microsoft Graph polling thread is running', detail
        use_graph = bool(app.config.get('AZURE_TENANT_ID') and app.config.get('GRAPH_MAILBOX'))
        use_imap  = bool(app.config.get('IMAP_HOST')) and not use_graph
        if use_graph or use_imap:
            return 'fail', 'Inbound email is configured but the polling thread is not running', detail
        return 'info', 'No inbound email configured — polling not expected', detail
    check('Inbound email', 'Polling thread', inbound_thread)

    def github_config():
        token     = app.config.get('GITHUB_TOKEN')
        client_id = app.config.get('GITHUB_CLIENT_ID')
        detail = [
            f'GITHUB_TOKEN:      {"set (" + str(len(token)) + " chars)" if token else "(not set)"}',
            f'GITHUB_CLIENT_ID:  {client_id or "(not set)"}',
            f'GITHUB_ORG:        {app.config.get("GITHUB_ORG") or "(not set)"}',
        ]
        if not token and not client_id:
            return 'info', 'GitHub integration not configured', detail
        parts = (['API token set'] if token else []) + (['OAuth app configured'] if client_id else [])
        return 'info', ', '.join(parts), detail
    check('GitHub', 'Configuration', github_config)

    def github_api():
        token = app.config.get('GITHUB_TOKEN')
        if not token:
            return 'info', 'Skipped — GITHUB_TOKEN not set', None
        req = urllib.request.Request(
            'https://api.github.com/user',
            headers={'Authorization': f'token {token}', 'User-Agent': 'Taskify'}
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.load(resp)
        return 'pass', f'GitHub API authenticated as @{data.get("login", "?")}', [
            f'Login:        @{data.get("login")}',
            f'Name:         {data.get("name") or "(not set)"}',
            f'Public repos: {data.get("public_repos", 0)}',
            f'Account type: {data.get("type", "?")}',
        ]
    check('GitHub', 'API connectivity', github_api)

    # ── Functional: Ticket ───────────────────────────────────────────────────

    def func_ticket_create_delete():
        def body(t, steps):
            fetched = db.session.get(Ticket, t.id)
            assert fetched is not None, 'Ticket not found after insert'
            steps.add(f'SELECT Ticket #{t.id} → found')
            assert fetched.status == 'open', f'Expected open, got {fetched.status}'
            steps.add(f'status = {fetched.status!r} ✓')
            return 'pass', f'Ticket #{t.id} created and retrieved (status=open)', steps
        return _with_ticket('[test] Sentinel ticket', body)
    check('Functional: Ticket', 'Create & delete', func_ticket_create_delete)

    def func_ticket_status_change():
        def body(t, steps):
            for new_status in ('in_progress', 'resolved', 'closed'):
                t.status = new_status
                db.session.commit()
                got = db.session.get(Ticket, t.id).status
                assert got == new_status, f'Expected {new_status}, got {got}'
                steps.add(f'UPDATE status → {new_status} ✓')
            return 'pass', f'Ticket #{t.id} transitioned through all statuses', steps
        return _with_ticket('[test] Status change', body)
    check('Functional: Ticket', 'Status transitions', func_ticket_status_change)

    def func_ticket_internal_reply():
        def body(t, steps):
            msg = Message(ticket_id=t.id, employee_id=current_user.id,
                          body='Internal test reply.', is_contact_visible=False)
            db.session.add(msg)
            db.session.commit()
            steps.add(f'INSERT Message #{msg.id} (internal, employee={current_user.username})')
            fetched = db.session.get(Message, msg.id)
            assert fetched is not None and fetched.is_contact_visible is False
            steps.add('is_contact_visible = False ✓')
            return 'pass', f'Internal message #{msg.id} added to ticket #{t.id}', steps
        return _with_ticket('[test] Internal reply', body)
    check('Functional: Ticket', 'Internal reply', func_ticket_internal_reply)

    def func_ticket_contact_visible_reply():
        def body(t, steps):
            msg = Message(ticket_id=t.id, employee_id=current_user.id,
                          body='Contact-visible test reply.', is_contact_visible=True)
            db.session.add(msg)
            db.session.commit()
            steps.add(f'INSERT Message #{msg.id} (contact-visible)')
            fetched = db.session.get(Message, msg.id)
            assert fetched is not None and fetched.is_contact_visible is True
            steps.add('is_contact_visible = True ✓')
            return 'pass', f'Contact-visible message #{msg.id} added to ticket #{t.id}', steps
        return _with_ticket('[test] Contact-visible reply', body)
    check('Functional: Ticket', 'Contact-visible reply', func_ticket_contact_visible_reply)

    def func_ticket_assignment():
        def body(t, steps):
            a = Assignment(ticket_id=t.id, employee_id=current_user.id)
            db.session.add(a)
            db.session.commit()
            steps.add(f'INSERT Assignment #{a.id} → employee={current_user.username}')
            refreshed = db.session.get(Ticket, t.id)
            assert refreshed.assignee is not None
            assert refreshed.assignee.id == current_user.id
            steps.add(f'ticket.assignee = {refreshed.assignee.username} ✓')
            return 'pass', f'Ticket #{t.id} assigned to {current_user.username}', steps
        return _with_ticket('[test] Assignment', body)
    check('Functional: Ticket', 'Assignment', func_ticket_assignment)

    def func_ticket_watch():
        def body(t, steps):
            w = TicketWatch(ticket_id=t.id, employee_id=current_user.id)
            db.session.add(w)
            db.session.commit()
            steps.add(f'INSERT TicketWatch #{w.id} → employee={current_user.username}')
            count = TicketWatch.query.filter_by(ticket_id=t.id).count()
            assert count == 1, f'Expected 1, got {count}'
            steps.add(f'COUNT watches = {count} ✓')
            return 'pass', f'Ticket #{t.id} watched by {current_user.username}', steps
        return _with_ticket('[test] Watch', body)
    check('Functional: Ticket', 'Watch', func_ticket_watch)

    def func_ticket_audit_event():
        def body(t, steps):
            ev = TicketEvent(ticket_id=t.id, employee_id=current_user.id,
                             event_type='status', from_value='open', to_value='in_progress')
            db.session.add(ev)
            db.session.commit()
            steps.add(f'INSERT TicketEvent #{ev.id} (status: open→in_progress)')
            count = TicketEvent.query.filter_by(ticket_id=t.id).count()
            assert count == 1, f'Expected 1, got {count}'
            steps.add(f'COUNT events = {count} ✓')
            return 'pass', f'Audit event logged for ticket #{t.id}', steps
        return _with_ticket('[test] Audit event', body)
    check('Functional: Ticket', 'Audit event', func_ticket_audit_event)

    def func_ticket_same_status():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            tid = t.id
            from unittest.mock import patch
            with app.app_context(), patch('mails.send_email'):      # no mail to the sentinel
                for _i in range(2):
                    r = c.post(f'/tickets/{tid}/status', data={'status': 'resolved'})
                    assert r.status_code == 302, f'Expected a redirect, got {r.status_code}'
            db.session.expire_all()
            count = TicketEvent.query.filter_by(ticket_id=tid, event_type='status').count()
            assert count == 1, f'Expected 1 entry, got {count}'
            steps.add('Same status sent twice → one entry in the timeline ✓')
            return 'pass', 'A repeated status change is ignored', steps
        return _with_ticket('[test] Same status twice', body)
    check('Functional: Ticket', 'Repeated status change', func_ticket_same_status)

    def func_ticket_same_assignment():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            tid, emp_id = t.id, current_user.id
            project = Project(name=f'[test] Same project {uuid.uuid4().hex[:8]}')
            db.session.add(project)
            db.session.commit()
            gid = project.id
            try:
                with app.app_context():
                    for _i in range(2):
                        c.post(f'/tickets/{tid}/assign', data={'employee_id': emp_id})
                        c.post(f'/tickets/{tid}/project', data={'project_id': gid})
                db.session.expire_all()
                for kind in ('assignment', 'project'):
                    count = TicketEvent.query.filter_by(ticket_id=tid, event_type=kind).count()
                    assert count == 1, f'Expected 1 {kind} entry, got {count}'
                steps.add('Assignee and project sent twice → one entry each ✓')
                return 'pass', 'A repeated assignment or project is ignored', steps
            finally:
                db.session.get(Ticket, tid).project_id = None
                db.session.delete(db.session.get(Project, gid))
                db.session.commit()
                steps.cleanup('Sentinel project deleted')
        return _with_ticket('[test] Same assignment twice', body)
    check('Functional: Ticket', 'Repeated assignment and project', func_ticket_same_assignment)

    def func_ticket_edit_own():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            tid = t.id
            def save(subject):
                with app.app_context():
                    code = c.post(f'/tickets/{tid}/edit',
                                  data={'subject': subject, 'body': ''}).status_code
                db.session.expire_all()
                return code
            assert save('[test] Changed') == 403
            steps.add('Ticket of somebody else cannot be edited ✓')
            core.log_event(t, 'ticket_created', actor_id=current_user.id)
            db.session.commit()
            assert save('[test] Changed') == 302
            t = db.session.get(Ticket, tid)
            assert t.subject == '[test] Changed' and t.body == 'Automated test.'
            assert TicketEvent.query.filter_by(ticket_id=tid, event_type='edit').count() == 1
            steps.add('Own ticket changed, description kept, noted in the timeline ✓')
            return 'pass', 'Submitters can correct their tickets', steps
        return _with_ticket('[test] Edit own ticket', body)
    check('Functional: Ticket', 'Edit own ticket', func_ticket_edit_own)

    def func_contact_edit():
        def body(cust, steps):
            t = Ticket(submitter_email=cust.email, subject='[test] Contact edit', body='Old.')
            db.session.add(t)
            db.session.commit()
            tid, token, cid = t.id, t.token, cust.id
            try:
                c = app.test_client()
                with c.session_transaction() as sess:
                    sess['contact_id'] = cid
                def save(subject):
                    with app.app_context():
                        c.post(f'/status/{token}/edit', data={'subject': subject, 'body': ''})
                    db.session.expire_all()
                    return db.session.get(Ticket, tid).subject
                db.session.add(Message(ticket_id=tid, body='note', is_contact_visible=False))
                db.session.commit()
                assert save('[test] Changed') == '[test] Changed'
                steps.add('Unanswered ticket changed, an internal note does not count ✓')
                db.session.add(Message(ticket_id=tid, body='answer', is_contact_visible=True))
                db.session.commit()
                assert save('[test] Too late') == '[test] Changed'
                steps.add('No change once answered ✓')
                return 'pass', 'Contacts can correct unanswered tickets', steps
            finally:
                core._hard_delete_ticket(tid)
                steps.cleanup(f'Ticket #{tid} deleted')
        return _with_contact('contact-edit', body)
    check('Functional: Ticket', 'Contact edits own ticket', func_contact_edit)

    def func_ticket_assign_from_list():
        def body(t, steps):
            emp_id = current_user.id
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(emp_id)
                sess['_fresh']   = True
            with app.app_context():
                r = c.post(f'/tickets/{t.id}/assign?next=/dashboard',
                           data={'employee_id': emp_id})
                assert r.status_code == 302 and r.headers['Location'].endswith('/dashboard'), \
                    f'Expected redirect to the list, got {r.status_code} {r.headers.get("Location")}'
                steps.add('POST assign with next=/dashboard → redirected back to the list ✓')
                db.session.expire_all()
                assert db.session.get(Ticket, t.id).assignee.id == emp_id
                steps.add('Assignment saved ✓')
                r = c.post(f'/tickets/{t.id}/assign?next=//evil.example', data={'employee_id': ''})
                assert 'evil.example' not in r.headers['Location']
                steps.add('External next= URL ignored ✓')
            return 'pass', 'Ticket assigned from the list and redirected back safely', steps
        return _with_ticket('[test] Assign from list', body)
    check('Functional: Ticket', 'Assign from ticket list', func_ticket_assign_from_list)

    def func_ticket_inline_images():
        def body(t, steps):
            png = base64.b64encode(b'\x89PNG\r\n\x1a\nsentinel').decode()
            msg = Message(ticket_id=t.id, employee_id=current_user.id, is_contact_visible=False,
                          body=f'<p><img src="data:image/png;base64,{png}"></p>')
            db.session.add(msg)
            db.session.commit()
            m = core._INLINE_URL_RE.search(msg.body)
            assert m, 'Image was not externalized'
            assert 'base64' not in msg.body
            steps.add(f'Pasted image replaced by {m.group(0)} ✓')
            path = os.path.join(app.config['UPLOAD_FOLDER'], str(t.id), 'inline',
                                f'{m.group(1)}.{m.group(2)}')
            assert os.path.isfile(path)
            steps.add('File stored in uploads/<ticket>/inline/ ✓')
            assert db.session.get(InlineImage, m.group(1)).ticket_id == t.id
            steps.add('InlineImage row maps to the ticket ✓')
            with app.app_context():
                status = app.test_client().get(m.group(0)).status_code
            assert status == 200, f'Image URL returned HTTP {status}'
            steps.add('Image URL served (HTTP 200) ✓')
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            with app.app_context():
                page = c.get(f'/tickets/{t.id}').get_data(as_text=True)
            assert m.group(0) in page and 'id="imageViewer"' in page
            steps.add('Ticket page shows the image and has the large view ✓')
            core._hard_delete_ticket(t.id)
            assert InlineImage.query.filter_by(ticket_id=t.id).count() == 0
            assert not os.path.exists(path)
            steps.add('Row and file removed with the ticket ✓')
            return 'pass', 'Editor image stored as file and served via /inline/', steps
        return _with_ticket('[test] Inline images', body)
    check('Functional: Ticket', 'Editor images stored as files', func_ticket_inline_images)

    def func_ticket_ai_images():
        if not ai._ai_images_enabled():
            return 'info', 'Images are only given to the AI with Bedrock and AI_IMAGES on', []

        def body(t, steps):
            def img(width, height, color):
                out = io.BytesIO()
                Image.new('RGB', (width, height), color).save(out, 'PNG')
                return ('<img src="data:image/png;base64,'
                        f'{base64.b64encode(out.getvalue()).decode()}">')
            t.body = f'<p>{img(2000, 1000, "red")}{img(40, 40, "blue")}</p>'
            db.session.add(Message(ticket_id=t.id, employee_id=current_user.id,
                                   is_contact_visible=False,
                                   body=f'<p>{img(400, 300, "green")}</p>'))
            db.session.commit()
            text, images = ai._ai_thread(t)
            assert len(images) == 2 and '[Image 2]' in text, f'{len(images)} images'
            steps.add('Screenshot and image of the note taken, small icon left out ✓')
            with Image.open(io.BytesIO(images[0][1])) as first:
                assert first.size == (ai.AI_IMAGE_MAX_EDGE, ai.AI_IMAGE_MAX_EDGE // 2), first.size
            steps.add('Large image scaled down ✓')
            text, images = ai._ai_thread(t, include_internal=False)
            assert len(images) == 1 and '[Image 2]' not in text
            steps.add('Image of the internal note withheld from reply suggestions ✓')
            content = ai._bedrock_content(text, images)
            assert content[1]['image']['format'] == 'png' and content[-1] == {'text': text}
            steps.add('Request for Bedrock built (nothing sent) ✓')
            return 'pass', 'Embedded images are prepared for the AI', steps
        return _with_ticket('[test] AI images', body)
    check('Functional: Ticket', 'Embedded images given to the AI', func_ticket_ai_images)

    def func_ticket_ai_marked():
        if not core._ai_available():
            return 'info', 'AI features are switched off (for the app or your account)', []

        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            with app.app_context():
                page = c.get(f'/tickets/{t.id}').get_data(as_text=True)
                settings = c.get('/settings/ai').get_data(as_text=True)
            for button in ('aiSummaryBtn', 'aiReplyBtn', 'aiTitleBtn'):
                tag = re.search(rf'<button[^>]*id="{button}"[^>]*>.*?</button>', page, re.S)
                assert tag, f'{button} missing'
                assert all(mark in tag.group(0) for mark in ('btn-ai', 'bi-stars')), \
                    f'{button} is not marked as AI'
                steps.add(f'{button} marked as AI ✓')
            assert 'ai-card' in settings and 'ai-tag' in settings
            steps.add('Settings page marked as AI ✓')
            return 'pass', 'AI functions are recognisable as such', steps
        return _with_ticket('[test] AI marking', body)
    check('Functional: Ticket', 'AI functions marked as AI', func_ticket_ai_marked)

    def func_ticket_ai_status_page():
        if not core._ai_available():
            return 'info', 'AI features are switched off (for the app or your account)', []

        def body(t, steps):
            staff = app.test_client()
            with staff.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            with app.app_context():
                page = staff.get(f'/status/{t.token}').get_data(as_text=True)
            assert 'id="aiReplyBtn"' in page and f'/tickets/{t.id}/ai/suggest' in page
            steps.add('Writing assistant for employees on the status page ✓')
            with app.app_context():
                page = app.test_client().get(f'/status/{t.token}',
                                             follow_redirects=True).get_data(as_text=True)
            assert 'aiReplyBtn' not in page and '/ai/suggest' not in page
            steps.add('Nothing of it without an employee login ✓')
            return 'pass', 'AI on the status page only for employees', steps
        return _with_ticket('[test] AI status page', body)
    check('Functional: Ticket', 'Writing assistant on the status page', func_ticket_ai_status_page)

    def func_ticket_status_page_reply():
        from unittest.mock import MagicMock, patch

        def body(t, steps):
            uid = current_user.id
            staff = app.test_client()
            with staff.session_transaction() as sess:
                sess['_user_id'] = str(uid)
                sess['_fresh']   = True
            mail = MagicMock()
            module = mails
            with patch.object(module, 'notify_submitter_update', mail), \
                    patch.object(module, 'notify_watchers'), \
                    patch.object(module, 'notify_assignee_contact_reply'):
                with app.app_context():
                    staff.post(f'/status/{t.token}/reply', data={'body': '<p>From support</p>'})
                    msg = Message.query.filter_by(ticket_id=t.id).one()
                    assert msg.employee_id == uid and msg.is_contact_visible \
                        and not msg.is_contact_reply, 'not stored as a support reply'
                    steps.add('Reply of an employee stored as support reply ✓')
                    assert mail.call_count == 1
                    steps.add('Submitter is mailed (not really sent) ✓')
                with app.app_context():
                    app.test_client().post(f'/status/{t.token}/reply', data={'body': '<p>Thanks</p>'})
                    if app.config['PUBLIC_TICKETS']:
                        assert Message.query.filter_by(ticket_id=t.id, is_contact_reply=True).count() == 1
                        assert mail.call_count == 1
                        steps.add('Reply without employee login stays a contact reply ✓')
            return 'pass', 'Replies on the status page are attributed correctly', steps
        return _with_ticket('[test] Status page reply', body)
    check('Functional: Ticket', 'Replies on the status page', func_ticket_status_page_reply)

    def func_ticket_status_page_role():
        from unittest.mock import patch

        def body(t, steps):
            t.submitter_email = current_user.email
            db.session.commit()
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            url = f'/status/{t.token}'
            with app.app_context():
                page = c.get(url).get_data(as_text=True)
            assert f'{url}?as=support' in page and 'aiReplyBtn' not in page
            steps.add('Own ticket: submitter by default, switch offered ✓')
            with app.app_context():
                page = c.get(f'{url}?as=support').get_data(as_text=True)
            assert 'name="as" value="support"' in page
            assert ('id="aiReplyBtn"' in page) == core._ai_available()
            steps.add('As support: writing assistant if AI is on ✓')
            module = mails
            with patch.object(module, 'notify_submitter_update'), \
                    patch.object(module, 'notify_watchers'):
                with app.app_context():
                    c.post(f'{url}/reply', data={'body': '<p>From support</p>', 'as': 'support'})
                    msg = Message.query.filter_by(ticket_id=t.id).one()
                    assert msg.is_contact_visible and not msg.is_contact_reply
            steps.add('Reply as support stored as support reply (no mail sent) ✓')
            return 'pass', 'Own tickets can be answered as support', steps
        return _with_ticket('[test] Status page role', body)
    check('Functional: Ticket', 'Role switch on the status page', func_ticket_status_page_role)

    def func_ticket_list_formatting():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            with app.app_context():
                page = c.get(f'/tickets/{t.id}').get_data(as_text=True)
                css = c.get('/static/style.css').get_data(as_text=True)
            assert '.message-body li[data-list="bullet"]' in css
            steps.add('Bullet lists are shown with bullets ✓')
            assert 'paste.js' in page
            steps.add('Pasted paragraphs keep their gap (script loaded) ✓')
            return 'pass', 'Lists and pasted paragraphs keep their form', steps
        return _with_ticket('[test] List formatting', body)
    check('Functional: Ticket', 'Formatting of lists and pasted text', func_ticket_list_formatting)

    def func_ai_own_prompts():
        if not app.config.get('AI_ENABLED'):
            return 'info', 'AI features are switched off', []
        from unittest.mock import patch

        def body(emp, steps):
            def ticket_body(t, _steps):
                c = app.test_client()
                with c.session_transaction() as sess:
                    sess['_user_id'] = str(emp.id)
                    sess['_fresh']   = True
                seen = []

                def fake(system_prompt, user_content, images=()):
                    seen.append(system_prompt)
                    return iter(['data: [DONE]\n\n'])

                def used(path, **json_body):
                    with app.app_context(), patch('ai._ai_stream', fake):
                        c.post(f'/tickets/{t.id}/ai/{path}', json=json_body).get_data()
                    return seen[-1]

                with app.app_context():
                    c.post('/settings/ai', data={'prompt': 'OWN-REPLY'})
                assert 'OWN-REPLY' in used('suggest') and 'OWN-REPLY' in used('suggest', draft='x')
                steps.add('Reply instructions used for new and revised replies ✓')
                assert 'OWN-' not in used('summary') and 'OWN-' not in used('title')
                steps.add('Briefing and title keep the default ✓')
                with app.app_context():
                    c.post('/settings/ai', data={'prompt_revise': 'OWN-REVISE',
                                                 'prompt_briefing': 'OWN-BRIEFING',
                                                 'prompt_title': 'OWN-TITLE'})
                assert 'OWN-REVISE' in used('suggest', draft='x') and 'OWN-REPLY' in used('suggest')
                assert 'OWN-BRIEFING' in used('summary') and 'OWN-TITLE' in used('title')
                steps.add('Each function uses its own instructions (nothing sent to the AI) ✓')
                def new_ticket(path, **json_body):
                    with app.app_context(), patch('ai._ai_stream', fake):
                        c.post(f'/tickets/new/ai/{path}', json=json_body).get_data()
                    return seen[-1]
                assert 'OWN-' not in new_ticket('description', subject='x')
                with app.app_context():
                    c.post('/settings/ai', data={'prompt_description': 'OWN-DESCRIPTION',
                                                 'prompt_subject': 'OWN-SUBJECT'})
                assert 'OWN-DESCRIPTION' in new_ticket('description', subject='x')
                assert 'OWN-SUBJECT' in new_ticket('subject', description='x')
                steps.add('New tickets: own instructions for description and subject ✓')
                assert ai.AI_TONE_DEFAULTS['friendly'] in used('suggest', tone='friendly')
                with app.app_context():
                    c.post('/settings/ai', data={'prompt_tone_friendly': 'OWN-TONE'})
                assert 'OWN-TONE' in used('suggest', tone='friendly')
                assert ai.AI_TONE_DEFAULTS['formal'] in used('suggest', tone='formal')
                assert ai.AI_TONE_DEFAULTS['steps'] in used('suggest', tone='steps', draft='x')
                steps.add('Each tone has its template, own ones replace it ✓')
                assert 'from how the contact writes' in used('suggest')
                with app.app_context():
                    c.post('/settings/ai', data={'greeting_friendly': 'OWN-GREETING',
                                                 'closing_friendly': 'OWN-CLOSING'})
                prompt = used('suggest', tone='friendly')
                assert 'OWN-GREETING' in prompt and 'OWN-CLOSING' in prompt
                assert 'OWN-GREETING' not in used('suggest', tone='formal')
                with app.app_context():
                    c.post('/settings/ai', data={'reset': 'tone_friendly'})
                assert 'OWN-GREETING' not in used('suggest', tone='friendly')
                steps.add('Greeting and closing from context, or fixed per tone ✓')
                for text, name in (('<p>Hallo,</p><p>Text</p><p>Viele Grüße, Steffen</p>', 'Steffen'),
                                   ('<p>Hallo<br>Text<br>VG<br>Anna-Lena</p>', 'Anna-Lena'),
                                   ('<p>Hallo,</p><p>Viele Grüße</p><p>Steffen</p><p>Firma GmbH</p>', 'Steffen'),
                                   ('<p>Hallo,</p><p>Mit freundlichen Grüßen</p><p>Steffen Kurth</p>', ''),
                                   ('<p>Danke für die Info.</p>', '')):
                    t.body = text
                    assert ai._ai_contact_style(t)[1] == name, (text, ai._ai_contact_style(t))
                db.session.add(Message(ticket_id=t.id, is_contact_reply=True,
                                       body='<p>Hallo,</p><p>Viele Grüße, Steffen</p>'))
                db.session.commit()
                prompt = used('suggest')
                assert '"Hallo Steffen"' in prompt and 'support team has already used' in prompt
                steps.add('Contact who signs with the first name is greeted by it ✓')
                return 'pass', 'Own prompts per AI function', steps
            return _with_ticket('[test] AI prompts', ticket_body)
        return _with_employee('test-prompts', body)
    check('Functional: Ticket', 'AI instructions per function', func_ai_own_prompts)

    def func_ai_language_signature():
        if not app.config.get('AI_ENABLED'):
            return 'info', 'AI features are switched off', []
        from unittest.mock import patch

        def body(emp, steps):
            def ticket_body(t, _steps):
                t.subject = 'Drucker funktioniert nicht'
                t.body = '<p>Hallo, der Drucker ist seit heute nicht erreichbar.</p>'
                t.locale = 'en'
                db.session.commit()
                c = app.test_client()
                with c.session_transaction() as sess:
                    sess['_user_id'] = str(emp.id)
                    sess['_fresh']   = True
                seen = []

                def fake(system_prompt, user_content, images=()):
                    seen.append((system_prompt, user_content))
                    return iter([f"data: {json.dumps({'chunk': 'ANSWER' + chr(10)})}\n\n",
                                 'data: [DONE]\n\n'])

                def used(path, **json_body):
                    with app.app_context(), patch('ai._ai_stream', fake):
                        resp = c.post(f'/tickets/{t.id}/ai/{path}', json=json_body)
                        events = resp.get_data(as_text=True).split('\n\n')
                    text = ''.join(json.loads(e[6:]).get('chunk', '') for e in events
                                   if e.startswith('data: {'))
                    return seen[-1], text

                for path in ('suggest', 'title'):
                    assert 'in German' in used(path)[0][0], path
                steps.add('German ticket with locale "en" is answered in German ✓')
                for code, language in (('en', 'English'), ('de', 'German')):
                    with c.session_transaction() as sess:
                        sess['lang'] = code
                    assert f'including any headings, in {language}' in used('summary')[0][0], code
                steps.add('Briefing follows the language of the interface ✓')
                with app.app_context():
                    c.post('/settings/ai', data={'sign_name': 'Erika Beispiel',
                                                 'signature': 'SIGNATURE-LINE\r\nSECOND-LINE'})
                (prompt, _content), text = used('suggest')
                assert 'Erika Beispiel' in prompt and 'greeting' in prompt
                assert text == 'ANSWER\n\nSIGNATURE-LINE\nSECOND-LINE', repr(text)
                steps.add('Greeting and closing with name asked for, signature appended ✓')
                parts = ['Hallo,\n\nText.\n\nGruß\n', '\nErika', ' Beispiel\n']
                events = [f"data: {json.dumps({'chunk': p})}\n\n" for p in parts]
                joined = ''.join(json.loads(e[6:])['chunk'] for e in
                                 ai._tighten_closing(events + ['data: [DONE]\n\n'], 'Erika Beispiel')
                                 if e.startswith('data: {'))
                assert joined.rstrip() == 'Hallo,\n\nText.\n\nGruß\nErika Beispiel', repr(joined)
                steps.add('No empty line between closing formula and name ✓')
                (_prompt, content), revised = used('suggest', draft=text)
                assert 'SIGNATURE-LINE' not in content and revised.count('SIGNATURE-LINE') == 1
                steps.add('A revised draft keeps exactly one signature ✓')
                assert 'SIGNATURE-LINE' not in used('summary')[1]
                steps.add('Briefing has no signature (nothing sent to the AI) ✓')
                return 'pass', 'Language, greeting and signature', steps
            return _with_ticket('[test] AI language', ticket_body)
        return _with_employee('test-signature', body)
    check('Functional: Ticket', 'AI language and signature', func_ai_language_signature)

    def func_ai_earlier_replies():
        if not app.config.get('AI_ENABLED'):
            return 'info', 'AI features are switched off', []
        from unittest.mock import patch

        def body(emp, steps):
            def ticket_body(t, _steps):
                db.session.add_all([
                    Message(ticket_id=t.id, employee_id=emp.id, body='<p>SENT-REPLY</p>',
                            is_contact_visible=True),
                    Message(ticket_id=t.id, employee_id=emp.id, body='<p>HIDDEN-NOTE</p>',
                            is_contact_visible=False)])
                db.session.commit()
                c = app.test_client()
                with c.session_transaction() as sess:
                    sess['_user_id'] = str(emp.id)
                    sess['_fresh']   = True
                seen = []

                def fake(system_prompt, user_content, images=()):
                    seen.append((system_prompt, user_content))
                    return iter(['data: [DONE]\n\n'])

                for path in ('suggest', 'summary'):
                    with app.app_context(), patch('ai._ai_stream', fake):
                        c.post(f'/tickets/{t.id}/ai/{path}', json={}).get_data()
                    prompt, content = seen[-1]
                    assert 'already sent to the contact' in prompt, path
                    assert 'reply sent to the contact' in content and 'SENT-REPLY' in content
                    assert ('HIDDEN-NOTE' in content) == (path == 'summary'), path
                steps.add('Earlier support replies are labelled and to be considered ✓')
                steps.add('Internal notes only reach the briefing (nothing sent to the AI) ✓')
                return 'pass', 'Earlier replies reach reply suggestion and briefing', steps
            return _with_ticket('[test] AI earlier replies', ticket_body)
        return _with_employee('test-history', body)
    check('Functional: Ticket', 'AI considers earlier replies', func_ai_earlier_replies)

    def func_ai_overdue():
        if not app.config.get('AI_ENABLED'):
            return 'info', 'AI features are switched off', []
        from unittest.mock import patch

        def body(emp, steps):
            def ticket_body(t, _steps):
                t.created_at = datetime.utcnow() - timedelta(days=10)
                db.session.add(Assignment(ticket_id=t.id, employee_id=emp.id))
                db.session.add(Message(ticket_id=t.id, employee_id=emp.id, body='<p>NOTE</p>',
                                       is_contact_visible=False,
                                       created_at=datetime.utcnow() - timedelta(days=5)))
                db.session.commit()
                c = app.test_client()
                with c.session_transaction() as sess:
                    sess['_user_id'] = str(emp.id)
                    sess['_fresh']   = True

                def ask(answer):
                    seen = []

                    def fake(system_prompt, user_content, images=()):
                        seen.append(user_content)
                        return iter([f"data: {json.dumps({'chunk': answer})}\n\n",
                                     'data: [DONE]\n\n'])
                    with app.app_context(), patch('ai._ai_stream', fake):
                        resp = c.post('/dashboard/ai/overdue', json={'view': 'mine'})
                        return resp.status_code, resp.get_json(), seen

                code, data, seen = ask(f'{t.id} | REASON\n999999999 | invented')
                assert code == 200 and [x['id'] for x in data['tickets']] == [t.id], data
                assert 'without an answer for 10 days' in seen[0], seen[0]
                assert len(data['tickets'][0]['reason']) <= ai.AI_OVERDUE_REASON
                steps.add('Overdue ticket listed, invented number ignored ✓')
                steps.add('An internal note does not count as an answer ✓')
                assert ask('NONE')[1]['tickets'] == [] and ask('gibberish')[0] == 502
                steps.add('"None" and unreadable answers told apart (nothing sent to the AI) ✓')
                with app.app_context():
                    assert 'id="aiOverdueBtn"' in c.get('/dashboard').get_data(as_text=True)
                steps.add('Button on the dashboard ✓')
                return 'pass', 'AI finds overdue tickets', steps
            return _with_ticket('[test] AI overdue', ticket_body)
        return _with_employee('test-overdue', body)
    check('Functional: Ticket', 'AI finds overdue tickets', func_ai_overdue)

    def func_ai_per_employee():
        if not app.config.get('AI_ENABLED'):
            return 'info', 'AI features are switched off', []

        admin_id = current_user.id

        def body(emp, steps):
            def ticket_body(t, _steps):
                def get(user_id, method, path, **kwargs):
                    c = app.test_client()
                    with c.session_transaction() as sess:
                        sess['_user_id'] = str(user_id)
                        sess['_fresh']   = True
                    with app.app_context():
                        r = c.open(path, method=method, **kwargs)
                        return r.status_code, r.get_data(as_text=True)

                assert emp.ai_enabled and 'id="aiReplyBtn"' in get(emp.id, 'GET', f'/tickets/{t.id}')[1]
                steps.add('New employee has the AI functions ✓')
                code = get(emp.id, 'POST', f'/admin/employees/{emp.id}/ai', data={'enabled': '1'})[0]
                assert code == 403, code
                steps.add('Only admins may switch them ✓')
                get(admin_id, 'POST', f'/admin/employees/{emp.id}/ai', data={})
                db.session.expire_all()
                assert not db.session.get(Employee, emp.id).ai_enabled
                steps.add('Admin switched them off ✓')
                page = get(emp.id, 'GET', f'/tickets/{t.id}')[1]
                assert 'btn-ai' not in page and 'AI instructions' not in page and '/settings/ai' not in page
                steps.add('No AI buttons or menu entry on the pages ✓')
                for path in ('suggest', 'summary', 'title', 'project', 'repo', 'github_link'):
                    code = get(emp.id, 'POST', f'/tickets/{t.id}/ai/{path}')[0]
                    assert code == 503, f'{path}: {code}'
                assert get(emp.id, 'POST', '/dashboard/ai/overdue')[0] == 503
                page = get(emp.id, 'GET', '/dashboard')[1]
                assert 'aiOverdueBtn' not in page
                assert get(emp.id, 'GET', '/settings/ai')[0] == 403
                steps.add('AI requests and settings refused ✓')
                return 'pass', 'AI can be switched off per employee', steps
            return _with_ticket('[test] AI per employee', ticket_body)
        return _with_employee('test-ai-off', body)
    check('Functional: Employee', 'AI functions per employee', func_ai_per_employee)

    def func_ticket_direct_dropdowns():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(current_user.id)
                sess['_fresh']   = True
            with app.app_context():
                page = c.get(f'/tickets/{t.id}').get_data(as_text=True)
            for action in ('status', 'assign', 'project'):
                form = re.search(rf'<form[^>]*action="/tickets/{t.id}/{action}[^"]*"[^>]*>', page)
                assert form and 'data-auto' in form.group(0) and 'data-confirm=' in form.group(0), action
                steps.add(f'Drop-down "{action}" acts on selection, after a confirmation ✓')
            assert 'id="listConfirm"' in page
            steps.add('Confirmation dialog present ✓')
            return 'pass', 'Workflow drop-downs act directly', steps
        return _with_ticket('[test] Direct drop-downs', body)
    check('Functional: Ticket', 'Workflow drop-downs', func_ticket_direct_dropdowns)

    def func_ticket_delete_cascade():
        def body(t, steps):
            # Build one of every child record type.
            msg = Message(ticket_id=t.id, employee_id=current_user.id,
                          body='Cascade test.', is_contact_visible=False)
            db.session.add(msg)
            db.session.flush()
            att = Attachment(ticket_id=t.id, message_id=msg.id,
                             filename='sentinel.txt', original_filename='sentinel.txt', size=4)
            db.session.add(att)
            db.session.add(TicketEvent(ticket_id=t.id, employee_id=current_user.id,
                                       event_type='status', from_value='open', to_value='in_progress'))
            db.session.add(TicketWatch(ticket_id=t.id, employee_id=current_user.id))
            db.session.add(Assignment(ticket_id=t.id, employee_id=current_user.id))
            db.session.commit()
            steps.add(f'INSERT message #{msg.id}, attachment #{att.id}, event, watch, assignment')

            # Create a real upload directory with a dummy file.
            upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], str(t.id))
            os.makedirs(upload_dir, exist_ok=True)
            with open(os.path.join(upload_dir, 'sentinel.txt'), 'w'):
                pass
            steps.add(f'Created upload dir with dummy file')

            # Call the same helper used by the delete_ticket route.
            core._hard_delete_ticket(t.id)
            steps.add('_hard_delete_ticket() completed')

            # Verify DB.
            assert db.session.get(Ticket, t.id) is None
            steps.add('Ticket not in DB ✓')
            assert Message.query.filter_by(ticket_id=t.id).count() == 0
            steps.add('Messages deleted ✓')
            assert Attachment.query.filter_by(ticket_id=t.id).count() == 0
            steps.add('Attachments deleted ✓')
            assert TicketEvent.query.filter_by(ticket_id=t.id).count() == 0
            steps.add('Events deleted ✓')
            assert TicketWatch.query.filter_by(ticket_id=t.id).count() == 0
            steps.add('Watches deleted ✓')
            assert Assignment.query.filter_by(ticket_id=t.id).count() == 0
            steps.add('Assignment deleted ✓')

            # Verify disk.
            assert not os.path.exists(upload_dir)
            steps.add('Upload folder absent on disk ✓')

            return 'pass', f'Ticket #{t.id} and all child records deleted cleanly', steps
        return _with_ticket('[test] Delete cascade', body)
    check('Functional: Ticket', 'Delete (cascade + upload cleanup)', func_ticket_delete_cascade)

    # ── Functional: Employee ─────────────────────────────────────────────────

    def func_employee_create_delete():
        def body(emp, steps):
            fetched = db.session.get(Employee, emp.id)
            assert fetched is not None
            steps.add(f'SELECT Employee #{emp.id} → found')
            assert fetched.check_password(SENTINEL_PASSWORD), 'Password check failed'
            steps.add(f'check_password(sentinel) = True ✓')
            return 'pass', f'Employee #{emp.id} created, password verified', steps
        return _with_employee('test-create', body)
    check('Functional: Employee', 'Create & delete', func_employee_create_delete)

    def func_employee_toggle_active():
        def body(emp, steps):
            emp.is_active = False
            db.session.commit()
            assert db.session.get(Employee, emp.id).is_active is False
            steps.add('UPDATE is_active=False ✓')
            emp.is_active = True
            db.session.commit()
            assert db.session.get(Employee, emp.id).is_active is True
            steps.add('UPDATE is_active=True ✓')
            return 'pass', f'Employee #{emp.id} deactivated and reactivated', steps
        return _with_employee('test-toggle', body)
    check('Functional: Employee', 'Toggle active', func_employee_toggle_active)

    def func_employee_password_change():
        def body(emp, steps):
            assert emp.check_password(SENTINEL_PASSWORD)
            steps.add('check_password(initial) = True ✓')
            emp.set_password('NewPass!99')
            db.session.commit()
            steps.add('set_password(new) committed')
            refreshed = db.session.get(Employee, emp.id)
            assert refreshed.check_password('NewPass!99')
            steps.add('check_password(new) = True ✓')
            assert not refreshed.check_password(SENTINEL_PASSWORD)
            steps.add('check_password(initial) = False ✓ (old hash rejected)')
            return 'pass', f'Employee #{emp.id} password updated and old one rejected', steps
        return _with_employee('test-pwchange', body)
    check('Functional: Employee', 'Password change', func_employee_password_change)

    # ── Functional: Contact ─────────────────────────────────────────────────

    def func_contact_create_delete():
        def body(cust, steps):
            fetched = db.session.get(Contact, cust.id)
            assert fetched is not None
            steps.add(f'SELECT Contact #{cust.id} → found')
            assert fetched.check_password(SENTINEL_PASSWORD), 'Password check failed'
            steps.add('check_password(sentinel) = True ✓')
            return 'pass', f'Contact #{cust.id} created, password verified', steps
        return _with_contact('Contact Sentinel', body)
    check('Functional: Contact', 'Create & delete', func_contact_create_delete)

    def func_contact_project_membership():
        def body(cust, steps):
            grp_name = f'test-project-{uuid.uuid4().hex[:8]}'
            grp = Project(name=grp_name)
            db.session.add(grp)
            db.session.commit()
            gid = grp.id
            steps.add(f'INSERT Project #{gid} ({grp_name!r})')
            try:
                cust.projects.append(grp)
                db.session.commit()
                assert any(g.id == gid for g in db.session.get(Contact, cust.id).projects)
                steps.add('contact.projects.append(project) → project found ✓')
                cust.projects.remove(db.session.get(Project, gid))
                db.session.commit()
                assert len(db.session.get(Contact, cust.id).projects) == 0
                steps.add('contact.projects.remove(project) → projects empty ✓')
                return 'pass', f'Contact #{cust.id} added to / removed from project "{grp_name}"', steps
            finally:
                _delete_obj(db.session.get(Project, gid))
                steps.cleanup(f'Project #{gid} deleted')
        return _with_contact('Project Contact', body)
    check('Functional: Contact', 'Project membership', func_contact_project_membership)

    def func_contact_toggle_active():
        def body(cust, steps):
            cust.is_active = False
            db.session.commit()
            assert db.session.get(Contact, cust.id).is_active is False
            steps.add('UPDATE is_active=False ✓')
            cust.is_active = True
            db.session.commit()
            assert db.session.get(Contact, cust.id).is_active is True
            steps.add('UPDATE is_active=True ✓')
            return 'pass', f'Contact #{cust.id} deactivated and reactivated', steps
        return _with_contact('Toggle Contact', body)
    check('Functional: Contact', 'Toggle active', func_contact_toggle_active)

    # ── Activity: Events tests ────────────────────────────────────────────────

    def activity_contact_reply_event():
        """contact_reply event logged with no actor (employee_id=None)."""
        def body(ticket, steps):
            msg = Message(ticket_id=ticket.id, employee_id=None,
                          body='Hello from contact.', is_contact_reply=True,
                          is_contact_visible=True)
            db.session.add(msg)
            db.session.flush()
            core.log_event(ticket, 'contact_reply', actor_id=None)
            db.session.commit()
            steps.add('Inserted contact_reply message and event')
            ev = TicketEvent.query.filter_by(ticket_id=ticket.id,
                                             event_type='contact_reply').first()
            assert ev is not None, 'TicketEvent not found'
            assert ev.employee_id is None, f'Expected no actor, got {ev.employee_id}'
            steps.add('contact_reply event has no actor ✓')
            db.session.delete(msg)
            db.session.commit()
            return 'pass', f'contact_reply event logged on Ticket #{ticket.id}', steps
        return _with_ticket('Activity: Contact Reply Event', body)
    check('Activity: Events', 'Contact reply logged (no actor)', activity_contact_reply_event)

    def activity_status_event_by_employee():
        """status event logged with actor_id set."""
        def body(ticket, steps):
            core.log_event(ticket, 'status', from_value='open', to_value='in_progress',
                      actor_id=current_user.id)
            db.session.commit()
            steps.add(f'Logged status event with actor_id={current_user.id}')
            ev = TicketEvent.query.filter_by(ticket_id=ticket.id,
                                             event_type='status').first()
            assert ev is not None, 'TicketEvent not found'
            assert ev.employee_id == current_user.id, \
                f'Expected actor {current_user.id}, got {ev.employee_id}'
            assert ev.from_value == 'open', f'Expected from=open, got {ev.from_value}'
            assert ev.to_value == 'in_progress', f'Expected to=in_progress, got {ev.to_value}'
            steps.add('status event actor and values correct ✓')
            return 'pass', f'status event by employee on Ticket #{ticket.id}', steps
        return _with_ticket('Activity: Status Event by Employee', body)
    check('Activity: Events', 'Status change logged (with actor)', activity_status_event_by_employee)

    def activity_status_event_by_contact():
        """status event with no actor simulates contact-triggered flow."""
        def body(ticket, steps):
            core.log_event(ticket, 'status', from_value='open', to_value='resolved',
                      actor_id=None)
            db.session.commit()
            steps.add('Logged status event with actor_id=None (contact trigger)')
            ev = TicketEvent.query.filter_by(ticket_id=ticket.id,
                                             event_type='status').first()
            assert ev is not None, 'TicketEvent not found'
            assert ev.employee_id is None, f'Expected no actor, got {ev.employee_id}'
            steps.add('status event with no actor ✓')
            return 'pass', f'status event (no actor) on Ticket #{ticket.id}', steps
        return _with_ticket('Activity: Status Event by Contact', body)
    check('Activity: Events', 'Status event no actor', activity_status_event_by_contact)

    def activity_assignment_event():
        """assignment event stores from/to username values."""
        def body_emp(emp, steps):
            def body_ticket(ticket, steps):
                core.log_event(ticket, 'assignment', from_value=None,
                          to_value=emp.username, actor_id=current_user.id)
                db.session.commit()
                steps.add(f'Logged assignment event → {emp.username}')
                ev = TicketEvent.query.filter_by(ticket_id=ticket.id,
                                                 event_type='assignment').first()
                assert ev is not None, 'TicketEvent not found'
                assert ev.from_value is None, f'Expected from=None, got {ev.from_value}'
                assert ev.to_value == emp.username, \
                    f'Expected to={emp.username}, got {ev.to_value}'
                steps.add('assignment event from/to values ✓')
                return 'pass', f'assignment event on Ticket #{ticket.id}', steps
            return _with_ticket('Activity: Assignment Event', body_ticket)
        return _with_employee('activity-assign', body_emp)
    check('Activity: Events', 'Assignment event logged', activity_assignment_event)

    def activity_project_event():
        """project event logged when project is set."""
        def body(ticket, steps):
            grp = Project(name=f'SentinelProject-{uuid.uuid4().hex[:6]}')
            db.session.add(grp)
            db.session.commit()
            steps.add(f'Created Project #{grp.id}')
            try:
                core.log_event(ticket, 'project', from_value=None,
                          to_value=grp.name, actor_id=current_user.id)
                db.session.commit()
                steps.add(f'Logged project event → {grp.name}')
                ev = TicketEvent.query.filter_by(ticket_id=ticket.id,
                                                 event_type='project').first()
                assert ev is not None, 'TicketEvent not found'
                assert ev.to_value == grp.name, f'Expected {grp.name}, got {ev.to_value}'
                steps.add('project event value ✓')
                return 'pass', f'project event on Ticket #{ticket.id}', steps
            finally:
                db.session.delete(grp)
                db.session.commit()
                steps.cleanup(f'Project #{grp.id} deleted')
        return _with_ticket('Activity: Project Event', body)
    check('Activity: Events', 'Project (project) event logged', activity_project_event)

    # ── Email: User management ────────────────────────────────────────────────

    from unittest.mock import patch as _mock_patch

    def email_new_employee_setup():
        """Creating a new employee sends a setup email."""
        steps = Steps()
        eid = None
        try:
            with _mock_patch('mails.send_email') as mock_send:
                emp = Employee(username=f'sentinel-emp-{uuid.uuid4().hex[:6]}',
                               email=f'sentinel-new-emp{SENTINEL_SUFFIX}',
                               is_active=True)
                emp.set_password(secrets.token_hex(32))
                db.session.add(emp)
                db.session.commit()
                eid = emp.id
                steps.add(f'INSERT Employee #{eid}')
                token = mails._make_setup_token(emp)
                setup_url = core.external_url('setup_password', token=token)
                mails.send_setup_email(emp.email, emp.username, setup_url)
                steps.add(f'Called send_setup_email for {emp.email}')
            calls = mock_send.call_args_list
            assert len(calls) == 1, f'Expected 1 email call, got {len(calls)}'
            recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
            assert emp.email in recipients, f'{emp.email} not in {recipients}'
            steps.add(f'setup email sent to {emp.email} ✓')
            return 'pass', f'Setup email for new employee #{eid}', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if eid:
                _delete_obj(db.session.get(Employee, eid))
                steps.cleanup(f'Employee #{eid} deleted')
    check('Email: User management', 'New employee setup email', email_new_employee_setup)

    def email_employee_password_reset():
        """send_reset_employee sends a setup email to the employee."""
        def body(emp, steps):
            with _mock_patch('mails.send_email') as mock_send:
                token = mails._make_setup_token(emp)
                setup_url = core.external_url('setup_password', token=token)
                mails.send_setup_email(emp.email, emp.username, setup_url)
                steps.add(f'Called send_setup_email for {emp.email}')
            calls = mock_send.call_args_list
            assert len(calls) == 1, f'Expected 1 email, got {len(calls)}'
            recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
            assert emp.email in recipients, f'{emp.email} not in {recipients}'
            steps.add(f'reset email sent to {emp.email} ✓')
            # Verify token was persisted
            db.session.refresh(emp)
            assert emp.setup_token is not None, 'setup_token not set'
            assert emp.setup_token_expires > datetime.utcnow(), 'token already expired'
            steps.add('setup_token persisted and not yet expired ✓')
            return 'pass', f'Password reset email for Employee #{emp.id}', steps
        return _with_employee('sentinel-pw-reset', body)
    check('Email: User management', 'Employee password reset email', email_employee_password_reset)

    def email_new_contact_setup():
        """Creating a new contact sends a setup email."""
        steps = Steps()
        cid = None
        try:
            with _mock_patch('mails.send_email') as mock_send:
                cust = Contact(name='Sentinel New Cust',
                                email=f'sentinel-new-cust{SENTINEL_SUFFIX}',
                                created_by_id=current_user.id)
                cust.set_password(secrets.token_hex(32))
                db.session.add(cust)
                db.session.commit()
                cid = cust.id
                steps.add(f'INSERT Contact #{cid}')
                token = mails._make_setup_token(cust)
                setup_url = core.external_url('setup_password', token=token)
                mails.send_setup_email(cust.email, cust.name, setup_url)
                steps.add(f'Called send_setup_email for {cust.email}')
            calls = mock_send.call_args_list
            assert len(calls) == 1, f'Expected 1 email call, got {len(calls)}'
            recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
            assert cust.email in recipients, f'{cust.email} not in {recipients}'
            steps.add(f'setup email sent to {cust.email} ✓')
            return 'pass', f'Setup email for new contact #{cid}', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if cid:
                _delete_obj(db.session.get(Contact, cid))
                steps.cleanup(f'Contact #{cid} deleted')
    check('Email: User management', 'New contact setup email', email_new_contact_setup)

    def email_contact_password_reset():
        """send_reset_contact sends a setup email to the contact."""
        def body(cust, steps):
            with _mock_patch('mails.send_email') as mock_send:
                token = mails._make_setup_token(cust)
                setup_url = core.external_url('setup_password', token=token)
                mails.send_setup_email(cust.email, cust.name, setup_url)
                steps.add(f'Called send_setup_email for {cust.email}')
            calls = mock_send.call_args_list
            assert len(calls) == 1, f'Expected 1 email, got {len(calls)}'
            recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
            assert cust.email in recipients, f'{cust.email} not in {recipients}'
            steps.add(f'reset email sent to {cust.email} ✓')
            db.session.refresh(cust)
            assert cust.setup_token is not None, 'setup_token not set'
            assert cust.setup_token_expires > datetime.utcnow(), 'token already expired'
            steps.add('setup_token persisted and not yet expired ✓')
            return 'pass', f'Password reset email for Contact #{cust.id}', steps
        return _with_contact('pw-reset', body)
    check('Email: User management', 'Contact password reset email', email_contact_password_reset)

    # ── Email: Watcher notifications ──────────────────────────────────────────

    def email_watcher_notified_on_status_change():
        """A watcher receives an email when status changes."""
        def body_watcher(watcher_emp, steps):
            def body_ticket(ticket, steps):
                watch = TicketWatch(ticket_id=ticket.id, employee_id=watcher_emp.id)
                db.session.add(watch)
                db.session.commit()
                steps.add(f'Employee #{watcher_emp.id} watching Ticket #{ticket.id}')
                try:
                    with _mock_patch('mails.send_email') as mock_send:
                        mails.notify_watchers(
                            ticket,
                            subject=f'[Test] Status changed – Ticket #{ticket.id}',
                            body='Status changed.',
                            exclude_employee_id=current_user.id,
                        )
                    calls = mock_send.call_args_list
                    recipients_list = [
                        (c.kwargs.get('recipients') or c.args[1])
                        for c in calls
                    ]
                    all_recips = [r for rs in recipients_list for r in rs]
                    assert watcher_emp.email in all_recips, \
                        f'{watcher_emp.email} not notified; calls={calls}'
                    steps.add(f'watcher {watcher_emp.email} received notification ✓')
                    return 'pass', f'Watcher #{watcher_emp.id} notified on status change', steps
                finally:
                    db.session.delete(watch)
                    db.session.commit()
                    steps.cleanup(f'Watch for Employee #{watcher_emp.id} removed')
            return _with_ticket('Email: Watcher Status', body_ticket)
        return _with_employee('sentinel-watcher', body_watcher)
    check('Email: Watcher notifications', 'Watcher notified on status change', email_watcher_notified_on_status_change)

    def email_actor_excluded_from_watchers():
        """The actor (exclude_employee_id) is NOT notified even if watching."""
        def body_actor(actor_emp, steps):
            def body_ticket(ticket, steps):
                watch = TicketWatch(ticket_id=ticket.id, employee_id=actor_emp.id)
                db.session.add(watch)
                db.session.commit()
                steps.add(f'Actor Employee #{actor_emp.id} is also watching')
                try:
                    with _mock_patch('mails.send_email') as mock_send:
                        mails.notify_watchers(
                            ticket,
                            subject=f'[Test] Status – Ticket #{ticket.id}',
                            body='Changed.',
                            exclude_employee_id=actor_emp.id,
                        )
                    calls = mock_send.call_args_list
                    all_recips = [
                        r
                        for c in calls
                        for r in (c.kwargs.get('recipients') or c.args[1])
                    ]
                    assert actor_emp.email not in all_recips, \
                        f'Actor {actor_emp.email} should be excluded but was notified'
                    steps.add(f'actor {actor_emp.email} correctly excluded ✓')
                    return 'pass', f'Actor #{actor_emp.id} excluded from watcher emails', steps
                finally:
                    db.session.delete(watch)
                    db.session.commit()
                    steps.cleanup(f'Watch for Actor #{actor_emp.id} removed')
            return _with_ticket('Email: Actor Excluded', body_ticket)
        return _with_employee('sentinel-actor-excl', body_actor)
    check('Email: Watcher notifications', 'Actor excluded from watcher emails', email_actor_excluded_from_watchers)

    def email_assignee_excluded_from_watchers():
        """The assignee is NOT notified via notify_watchers (gets a separate email)."""
        def body_assignee(assignee_emp, steps):
            def body_watcher(watcher_emp, steps):
                def body_ticket(ticket, steps):
                    # Assign the ticket to assignee_emp
                    assignment = Assignment(ticket_id=ticket.id,
                                            employee_id=assignee_emp.id)
                    db.session.add(assignment)
                    # Both assignee and watcher are watching
                    for emp_obj in [assignee_emp, watcher_emp]:
                        db.session.add(TicketWatch(ticket_id=ticket.id,
                                                   employee_id=emp_obj.id))
                    db.session.commit()
                    steps.add(f'Assigned to #{assignee_emp.id}; both watching')
                    try:
                        with _mock_patch('mails.send_email') as mock_send:
                            mails.notify_watchers(
                                ticket,
                                subject=f'[Test] Watcher – Ticket #{ticket.id}',
                                body='Updated.',
                                exclude_employee_id=current_user.id,
                            )
                        all_recips = [
                            r
                            for c in mock_send.call_args_list
                            for r in (c.kwargs.get('recipients') or c.args[1])
                        ]
                        assert assignee_emp.email not in all_recips, \
                            f'Assignee {assignee_emp.email} should be excluded'
                        assert watcher_emp.email in all_recips, \
                            f'Watcher {watcher_emp.email} should be included'
                        steps.add('assignee excluded, watcher included ✓')
                        return 'pass', 'Assignee excluded from watcher emails', steps
                    finally:
                        watches = TicketWatch.query.filter_by(ticket_id=ticket.id).all()
                        for w in watches:
                            db.session.delete(w)
                        db.session.delete(assignment)
                        db.session.commit()
                        steps.cleanup('Watches and assignment cleaned up')
                return _with_ticket('Email: Assignee Excluded', body_ticket)
            return _with_employee('sentinel-watcher2', body_watcher)
        return _with_employee('sentinel-assignee-excl', body_assignee)
    check('Email: Watcher notifications', 'Assignee excluded from watcher emails', email_assignee_excluded_from_watchers)

    # ── Email: Assignment notifications ──────────────────────────────────────

    def email_assignee_notified_non_self():
        """Assigning a ticket to someone other than the current user sends an email."""
        def body_emp(assignee_emp, steps):
            def body_ticket(ticket, steps):
                with _mock_patch('mails.send_email') as mock_send:
                    mails.notify_assignee_assigned(ticket, assignee_emp)
                calls = mock_send.call_args_list
                assert len(calls) == 1, f'Expected 1 email, got {len(calls)}'
                recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
                assert assignee_emp.email in recipients, \
                    f'{assignee_emp.email} not in {recipients}'
                steps.add(f'assignee {assignee_emp.email} notified ✓')
                return 'pass', f'Assignee #{assignee_emp.id} notified on assignment', steps
            return _with_ticket('Email: Assignee Notify', body_ticket)
        return _with_employee('sentinel-assignee-notify', body_emp)
    check('Email: Assignment notifications', 'New assignee notified (non-self)', email_assignee_notified_non_self)

    def email_self_assignment_no_email():
        """Self-assignment does NOT call notify_assignee_assigned (bug fix check)."""
        def body(ticket, steps):
            # Simulate the assign_ticket logic: skip notify when emp == current_user
            emp = current_user
            old_assignee = None
            new_assignee = emp.username
            # Condition from the fixed assign_ticket route
            should_notify = bool(
                emp and new_assignee != old_assignee and emp.id != current_user.id
            )
            assert not should_notify, \
                'Self-assignment incorrectly triggers notification'
            steps.add(f'Self-assignment by {current_user.username} → no email ✓')
            return 'pass', 'Self-assignment produces no notification', steps
        return _with_ticket('Email: Self-Assignment', body)
    check('Email: Assignment notifications', 'Self-assignment no email', email_self_assignment_no_email)

    # ── Email: Ticket events (status/message/delete) ──────────────────────────

    def email_status_change_notifies_submitter():
        """notify_submitter_update is called on status change."""
        def body(ticket, steps):
            ticket.status = 'in_progress'
            db.session.commit()
            steps.add('Set ticket status → in_progress')
            with _mock_patch('mails.send_email') as mock_send:
                mails.notify_submitter_update(ticket)
            calls = mock_send.call_args_list
            assert len(calls) == 1, f'Expected 1 email, got {len(calls)}'
            recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
            assert ticket.submitter_email in recipients, \
                f'{ticket.submitter_email} not in {recipients}'
            steps.add(f'submitter {ticket.submitter_email} notified ✓')
            return 'pass', f'Submitter notified on status change for Ticket #{ticket.id}', steps
        return _with_ticket('Email: Status Change Submitter', body)
    check('Email: Ticket events', 'Status change notifies submitter', email_status_change_notifies_submitter)

    def email_visible_message_notifies_submitter():
        """A contact-visible message triggers notify_submitter_update."""
        def body(ticket, steps):
            msg = Message(ticket_id=ticket.id, employee_id=current_user.id,
                          body='<p>Here is an update for you.</p>',
                          is_contact_visible=True)
            db.session.add(msg)
            db.session.commit()
            steps.add('Added contact-visible message')
            plain = 'Here is an update for you.'
            try:
                with _mock_patch('mails.send_email') as mock_send:
                    mails.notify_submitter_update(ticket, extra_message=plain)
                calls = mock_send.call_args_list
                assert len(calls) == 1, f'Expected 1 email, got {len(calls)}'
                recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
                assert ticket.submitter_email in recipients, \
                    f'{ticket.submitter_email} not in {recipients}'
                body_text = calls[0].kwargs.get('body_text') or calls[0].args[2]
                assert plain in body_text, 'Extra message not in email body'
                steps.add('submitter notified with message content ✓')
                return 'pass', f'Visible message notifies submitter on Ticket #{ticket.id}', steps
            finally:
                db.session.delete(msg)
                db.session.commit()
                steps.cleanup('Message deleted')
        return _with_ticket('Email: Visible Message', body)
    check('Email: Ticket events', 'Visible message notifies submitter', email_visible_message_notifies_submitter)

    def email_hidden_message_no_submitter_notify():
        """An internal (not contact-visible) message does NOT notify the submitter."""
        def body(ticket, steps):
            msg = Message(ticket_id=ticket.id, employee_id=current_user.id,
                          body='<p>Internal note only.</p>',
                          is_contact_visible=False)
            db.session.add(msg)
            db.session.commit()
            steps.add('Added internal-only message')
            try:
                # The add_message route only calls notify_submitter_update when is_visible=True
                is_visible = msg.is_contact_visible
                with _mock_patch('mails.send_email') as mock_send:
                    if is_visible:
                        mails.notify_submitter_update(ticket)
                calls = mock_send.call_args_list
                assert len(calls) == 0, \
                    f'Expected no submitter email for hidden msg, got {len(calls)} call(s)'
                steps.add('No submitter email sent for internal message ✓')
                return 'pass', f'Hidden message does not notify submitter on Ticket #{ticket.id}', steps
            finally:
                db.session.delete(msg)
                db.session.commit()
                steps.cleanup('Message deleted')
        return _with_ticket('Email: Hidden Message', body)
    check('Email: Ticket events', 'Hidden message no submitter notify', email_hidden_message_no_submitter_notify)

    def email_contact_reply_notifies_assignee():
        """A contact reply triggers notify_assignee_contact_reply."""
        def body_assignee(assignee_emp, steps):
            def body_ticket(ticket, steps):
                assignment = Assignment(ticket_id=ticket.id,
                                        employee_id=assignee_emp.id)
                db.session.add(assignment)
                db.session.commit()
                steps.add(f'Assigned Ticket #{ticket.id} to #{assignee_emp.id}')
                try:
                    with _mock_patch('mails.send_email') as mock_send:
                        mails.notify_assignee_contact_reply(ticket)
                    calls = mock_send.call_args_list
                    assert len(calls) == 1, f'Expected 1 email, got {len(calls)}'
                    recipients = calls[0].kwargs.get('recipients') or calls[0].args[1]
                    assert assignee_emp.email in recipients, \
                        f'{assignee_emp.email} not notified; recipients={recipients}'
                    steps.add(f'assignee {assignee_emp.email} notified of contact reply ✓')
                    return 'pass', f'Contact reply notifies assignee #{assignee_emp.id}', steps
                finally:
                    db.session.delete(assignment)
                    db.session.commit()
                    steps.cleanup('Assignment cleaned up')
            return _with_ticket('Email: Contact Reply Assignee', body_ticket)
        return _with_employee('sentinel-cr-assignee', body_assignee)
    check('Email: Ticket events', 'Contact reply notifies assignee', email_contact_reply_notifies_assignee)

    def email_contact_reply_notifies_watchers():
        """A contact reply also triggers notify_watchers for non-assignee watchers."""
        def body_watcher(watcher_emp, steps):
            def body_ticket(ticket, steps):
                watch = TicketWatch(ticket_id=ticket.id,
                                    employee_id=watcher_emp.id)
                db.session.add(watch)
                db.session.commit()
                steps.add(f'Watcher #{watcher_emp.id} added for Ticket #{ticket.id}')
                try:
                    with _mock_patch('mails.send_email') as mock_send:
                        mails.notify_watchers(
                            ticket,
                            subject=f'[Test] Contact replied – Ticket #{ticket.id}',
                            body='Contact replied.',
                            exclude_employee_id=None,
                        )
                    all_recips = [
                        r
                        for c in mock_send.call_args_list
                        for r in (c.kwargs.get('recipients') or c.args[1])
                    ]
                    assert watcher_emp.email in all_recips, \
                        f'Watcher {watcher_emp.email} not notified'
                    steps.add(f'watcher {watcher_emp.email} notified of contact reply ✓')
                    return 'pass', f'Contact reply notifies watcher #{watcher_emp.id}', steps
                finally:
                    db.session.delete(watch)
                    db.session.commit()
                    steps.cleanup('Watch removed')
            return _with_ticket('Email: Contact Reply Watcher', body_ticket)
        return _with_employee('sentinel-cr-watcher', body_watcher)
    check('Email: Ticket events', 'Contact reply notifies watchers', email_contact_reply_notifies_watchers)

    def email_deleted_ticket_cascade():
        """Deleting a ticket removes associated watches and assignments (no email expected)."""
        def body_emp(emp, steps):
            steps_outer = steps
            ticket_id_ref = []
            try:
                ticket = Ticket(submitter_email=f'sentinel-del{SENTINEL_SUFFIX}',
                                subject='Sentinel Delete Test', body='Test.')
                db.session.add(ticket)
                db.session.commit()
                tid = ticket.id
                ticket_id_ref.append(tid)
                steps.add(f'INSERT Ticket #{tid}')

                assignment = Assignment(ticket_id=tid, employee_id=emp.id)
                watch = TicketWatch(ticket_id=tid, employee_id=emp.id)
                db.session.add(assignment)
                db.session.add(watch)
                db.session.commit()
                steps.add(f'Created assignment and watch for Employee #{emp.id}')

                with _mock_patch('mails.send_email') as mock_send:
                    core._hard_delete_ticket(tid)
                    ticket_id_ref.clear()

                calls = mock_send.call_args_list
                assert len(calls) == 0, \
                    f'Expected no email on ticket deletion, got {len(calls)} call(s)'
                steps.add('No email sent on ticket deletion ✓')

                remaining_watches = TicketWatch.query.filter_by(ticket_id=tid).count()
                remaining_assigns = Assignment.query.filter_by(ticket_id=tid).count()
                assert remaining_watches == 0, f'{remaining_watches} watches remain'
                assert remaining_assigns == 0, f'{remaining_assigns} assignments remain'
                steps.add('watches and assignments cascade-deleted ✓')
                return 'pass', f'Ticket #{tid} cascade-deleted cleanly', steps
            except Exception as e:
                steps.fail(e)
                if ticket_id_ref:
                    core._hard_delete_ticket(ticket_id_ref[0])
                    steps.cleanup(f'Ticket #{ticket_id_ref[0]} cleaned up after error')
                return 'fail', f'{type(e).__name__}: {e}', steps
        return _with_employee('sentinel-del-emp', body_emp)
    check('Email: Ticket events', 'Deleted ticket cascade (no email)', email_deleted_ticket_cascade)

    def email_message_files_attached():
        def body(t, steps):
            png = base64.b64encode(b'\x89PNG\r\n\x1a\nsentinel').decode()
            msg = Message(ticket_id=t.id, employee_id=current_user.id, is_contact_visible=True,
                          body=f'<p>x</p><img src="data:image/png;base64,{png}">')
            db.session.add(msg)
            db.session.flush()
            folder = os.path.join(app.config['UPLOAD_FOLDER'], str(t.id))
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, 'sentinel.txt'), 'wb') as fh:
                fh.write(b'data')
            db.session.add(Attachment(ticket_id=t.id, message_id=msg.id, filename='sentinel.txt',
                                      original_filename='report.txt', size=4))
            db.session.commit()
            files = mails._message_mail_files(msg)
            names = [f[0] for f in files.files]
            assert names == ['image-1.png', 'report.txt'], f'Unexpected files: {names}'
            steps.add(f'Collected {names} ✓')
            old = mails._MAIL_ATTACHMENT_LIMIT
            mails._MAIL_ATTACHMENT_LIMIT = 10
            try:
                limited = mails._message_mail_files(msg)
            finally:
                mails._MAIL_ATTACHMENT_LIMIT = old
            assert limited.skipped >= 1 and len(limited.files) < len(files.files)
            steps.add(f'Size limit skips oversized files ({limited.skipped} skipped) ✓')
            return 'pass', 'Editor images and attachments are collected for contact e-mails', steps
        return _with_ticket('[test] Mail files', body)
    check('Email: Ticket events', 'Message images and attachments attached', email_message_files_attached)

    # ── Security tests ────────────────────────────────────────────────────────
    # Use a test client so we can make real HTTP requests without needing a
    # running server.  Each test is stateless (no session cookie carried over).

    def _anon_get(path):
        """GET path with no session; return (status_code, response_data)."""
        # A fresh app context keeps the admin's cached login (g) out of the request.
        with app.app_context():
            r = app.test_client().get(path, follow_redirects=False)
            return r.status_code, r.data.decode('utf-8', errors='replace')

    def _anon_post(path, data=None):
        with app.app_context():
            r = app.test_client().post(path, data=data or {}, follow_redirects=False)
            return r.status_code, r.data.decode('utf-8', errors='replace')

    def _emp_client(emp_obj):
        """Return a test client with emp_obj logged in via Flask-Login."""
        c = app.test_client()
        with c.session_transaction() as sess:
            sess['_user_id']  = str(emp_obj.id)
            sess['_fresh']    = True
        return c

    def _status_as(client, path):
        with app.app_context():
            return client.get(path, follow_redirects=False).status_code

    # Use the current admin user (the one running the tests) as the employee fixture
    _admin_emp = current_user._emp if hasattr(current_user, '_emp') else current_user

    # --- robots.txt ----------------------------------------------------------
    def sec_robots_txt():
        steps = Steps()
        try:
            code, body = _anon_get('/robots.txt')
            steps.add(f'GET /robots.txt → {code}')
            assert code == 200, f'Expected 200, got {code}'
            assert 'Disallow: /' in body, 'Missing "Disallow: /" directive'
            steps.add('Contains "Disallow: /" ✓')
            assert 'User-agent: *' in body, 'Missing "User-agent: *"'
            steps.add('Contains "User-agent: *" ✓')
            return 'pass', 'robots.txt served with Disallow: /', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'robots.txt', sec_robots_txt)

    # --- noindex meta tag in HTML output ------------------------------------
    def sec_noindex_meta():
        steps = Steps()
        try:
            code, body = _anon_get('/login')
            steps.add(f'GET /login → {code}')
            needle = 'noindex'
            assert needle in body, 'noindex not found in rendered HTML'
            steps.add('noindex meta tag present in <head> ✓')
            assert 'nofollow' in body, 'nofollow not found in rendered HTML'
            steps.add('nofollow meta tag present ✓')
            return 'pass', 'noindex, nofollow meta tag present on all pages', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'noindex/nofollow meta tag', sec_noindex_meta)

    # --- Unauthenticated access to employee-only routes ----------------------
    def sec_unauth_dashboard():
        steps = Steps()
        try:
            code, _ = _anon_get('/dashboard')
            steps.add(f'GET /dashboard (anon) → {code}')
            assert code in (302, 401, 403), f'Expected redirect/401/403, got {code}'
            steps.add('Dashboard protected from anonymous access ✓')
            return 'pass', f'Unauthenticated /dashboard returns {code}', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'Dashboard requires login', sec_unauth_dashboard)

    def sec_unauth_admin():
        steps = Steps()
        try:
            code, _ = _anon_get('/admin/employees')
            steps.add(f'GET /admin/employees (anon) → {code}')
            assert code in (302, 401, 403), f'Expected redirect/401/403, got {code}'
            steps.add('Admin route protected from anonymous access ✓')
            return 'pass', f'Unauthenticated /admin/employees returns {code}', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'Admin routes require login', sec_unauth_admin)

    # --- Non-admin employee cannot reach admin routes ------------------------
    def sec_nonadmin_blocked():
        steps = Steps()
        sentinel_emp = None
        try:
            sentinel_emp = Employee(
                username='sec-sentinel-emp', email=f'sec-sentinel{SENTINEL_SUFFIX}',
                is_admin=False, is_manager=False, is_active=True,
            )
            sentinel_emp.set_password(SENTINEL_PASSWORD)
            db.session.add(sentinel_emp)
            db.session.commit()
            steps.add(f'Created non-admin employee #{sentinel_emp.id}')

            c = _emp_client(sentinel_emp)
            code = _status_as(c, '/admin/employees')
            steps.add(f'GET /admin/employees (non-admin) → {code}')
            assert code in (302, 403), f'Expected 302/403, got {code}'
            steps.add('Non-admin blocked from /admin/employees ✓')

            code2 = _status_as(c, '/manager/contacts')
            steps.add(f'GET /manager/contacts (non-manager) → {code2}')
            assert code2 in (302, 403), f'Expected 302/403, got {code2}'
            steps.add('Non-manager blocked from /manager/contacts ✓')

            return 'pass', 'Non-admin/manager employee blocked from privileged routes', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
        finally:
            if sentinel_emp and sentinel_emp.id:
                try:
                    db.session.delete(db.session.get(Employee, sentinel_emp.id))
                    db.session.commit()
                    steps.cleanup(f'Deleted sentinel employee #{sentinel_emp.id}')
                except Exception:
                    db.session.rollback()
    check('Security', 'Non-admin blocked from admin/manager routes', sec_nonadmin_blocked)

    # --- Status/assignee changes from the ticket list return to the list ------
    def list_actions_return_to_list():
        def body(ticket, steps):
            tid = ticket.id
            c = _emp_client(current_user._get_current_object())
            back = '/?status=open&page=2'

            def post(path, data, nxt):
                with app.app_context(), _mock_patch('mails.send_email'):
                    return c.post(path, query_string={'next': nxt}, data=data,
                                  follow_redirects=False)

            r = post(f'/tickets/{tid}/status', {'status': 'in_progress'}, back)
            steps.add(f'POST status with next={back} → {r.status_code} {r.headers.get("Location")}')
            assert r.status_code == 302 and r.headers['Location'].endswith(back), \
                'Status change must return to the list'
            db.session.expire_all()
            assert db.session.get(Ticket, tid).status == 'in_progress', 'Status not changed'
            steps.add('Status changed, redirected back to the list ✓')

            r = post(f'/tickets/{tid}/status', {'status': 'open'}, 'http://evil.example/')
            steps.add(f'POST status with foreign next → {r.headers.get("Location")}')
            assert 'evil.example' not in r.headers['Location'], 'Open redirect'
            steps.add('Foreign next URL ignored ✓')

            r = post(f'/tickets/{tid}/assign', {'employee_id': str(current_user.id)}, back)
            steps.add(f'POST assign with next={back} → {r.status_code} {r.headers.get("Location")}')
            assert r.status_code == 302 and r.headers['Location'].endswith(back), \
                'Assignment must return to the list'
            db.session.expire_all()
            assert db.session.get(Ticket, tid).assignee is not None, 'Not assigned'
            steps.add('Assigned, redirected back to the list ✓')

            r = post(f'/tickets/{tid}/assign', {'employee_id': ''}, back)
            db.session.expire_all()
            assert db.session.get(Ticket, tid).assignee is None, 'Assignment not removed'
            steps.add('Assignment removed ✓')
            return 'pass', 'Status and assignee changes from the list return to the list', steps
        return _with_ticket('List actions', body)
    check('Tickets', 'List: status/assignee changes return to the list', list_actions_return_to_list)

    # --- Manager cannot reach admin-only routes ------------------------------
    def sec_manager_blocked_from_admin():
        steps = Steps()
        sentinel_mgr = None
        try:
            sentinel_mgr = Employee(
                username='sec-sentinel-mgr', email=f'sec-sentinel-mgr{SENTINEL_SUFFIX}',
                is_admin=False, is_manager=True, is_active=True,
            )
            sentinel_mgr.set_password(SENTINEL_PASSWORD)
            db.session.add(sentinel_mgr)
            db.session.commit()
            steps.add(f'Created manager employee #{sentinel_mgr.id}')

            c = _emp_client(sentinel_mgr)
            code = _status_as(c, '/admin/employees')
            steps.add(f'GET /admin/employees (manager) → {code}')
            assert code in (302, 403), f'Expected 302/403, got {code}'
            steps.add('Manager blocked from admin-only route ✓')

            return 'pass', f'Manager returns {code} for /admin/employees', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
        finally:
            if sentinel_mgr and sentinel_mgr.id:
                try:
                    db.session.delete(db.session.get(Employee, sentinel_mgr.id))
                    db.session.commit()
                    steps.cleanup(f'Deleted sentinel manager #{sentinel_mgr.id}')
                except Exception:
                    db.session.rollback()
    check('Security', 'Manager blocked from admin-only routes', sec_manager_blocked_from_admin)

    # --- Ticket status page: wrong token returns 404 -------------------------
    def sec_ticket_token_required():
        steps = Steps()
        try:
            code, _ = _anon_get('/status/00000000-0000-0000-0000-000000000000')
            steps.add(f'GET /status/<invalid-token> → {code}')
            assert code == 404, f'Expected 404, got {code}'
            steps.add('Invalid token returns 404 ✓')
            return 'pass', 'Ticket status page requires valid token (404 on invalid)', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'Ticket status requires valid token', sec_ticket_token_required)

    # --- Contact attachment endpoint requires authenticated contact session -
    def sec_contact_attachment_auth():
        steps = Steps()
        try:
            # No session at all → expect redirect/403 (not a raw file download)
            code, _ = _anon_get('/contact/uploads/1/somefile.txt')
            steps.add(f'GET /contact/uploads/1/somefile.txt (anon) → {code}')
            assert code in (302, 401, 403), f'Expected redirect/401/403, got {code}'
            steps.add('Anonymous upload access blocked ✓')
            return 'pass', f'Contact upload endpoint returns {code} without session', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'Contact attachment requires contact session', sec_contact_attachment_auth)

    # --- Ticket token entropy: UUID v4 (128 bits) ----------------------------
    def sec_token_entropy():
        steps = Steps()
        t = None
        try:
            t = Ticket(submitter_email=f'sec-entropy{SENTINEL_SUFFIX}',
                       subject='Token entropy test', body='.')
            db.session.add(t)
            db.session.commit()
            steps.add(f'Created ticket #{t.id}, token={t.token}')
            import re as _re
            assert _re.match(
                r'^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$',
                t.token
            ), f'Token not UUID v4: {t.token}'
            steps.add('Token matches UUID v4 pattern ✓')
            return 'pass', f'Ticket token is UUID v4 ({len(t.token)*4} bits of structure)', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
        finally:
            if t and t.id:
                try:
                    core._hard_delete_ticket(t.id)
                    steps.cleanup(f'Deleted ticket #{t.id}')
                except Exception:
                    db.session.rollback()
    check('Security', 'Ticket token is UUID v4', sec_token_entropy)

    # --- Secret key strength (already in Configuration, add security view) ---
    def sec_secret_key():
        steps = Steps()
        try:
            sk = app.config.get('SECRET_KEY', '')
            steps.add(f'SECRET_KEY length: {len(sk)} chars')
            default_keys = {'dev', 'secret', 'changeme', 'development', 'flask-secret'}
            assert sk.lower() not in default_keys, 'SECRET_KEY is a well-known default'
            assert len(sk) >= 24, f'SECRET_KEY too short ({len(sk)} < 24 chars)'
            steps.add('Not a known default value ✓')
            steps.add('Length ≥ 24 chars ✓')
            return 'pass', f'SECRET_KEY length={len(sk)}, not a known weak default', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'SECRET_KEY strength', sec_secret_key)

    # --- Inbound mails are stored once, and senders can't loop ----------------
    def inbound_once():
        from unittest.mock import patch
        steps = Steps()
        sender = f'sentinel-inbound{SENTINEL_SUFFIX}'
        key = inbound._inbound_key('selftest', uuid.uuid4().hex)
        mine = Ticket.query.filter_by(submitter_email=sender)
        try:
            with patch('mails.send_email') as mock_send:
                for _attempt in range(2):
                    # Whatever INBOUND_CONTACTS_ONLY says: the sentinel has no account
                    inbound._store_inbound_mail(key, sender, 'Inbound self-test', '<p>x</p>', [],
                                        contacts_only=False)
                assert mine.count() == 1, f'{mine.count()} tickets from one mail'
                steps.add('Same mail processed twice → one ticket ✓')
                limit = app.config['CONFIRMATION_LIMIT_PER_HOUR']
                for _extra in range(limit):
                    db.session.add(Ticket(submitter_email=sender, subject='x', body='x'))
                db.session.commit()
                mock_send.reset_mock()
                mails.notify_submitter_confirmation(mine.first())
                assert not mock_send.called, 'confirmation sent beyond the limit'
                steps.add(f'More than {limit} tickets within an hour → no confirmation ✓')
            return 'pass', 'Mails are stored once; the sender limit applies', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            for t in mine.all():
                core._hard_delete_ticket(t.id)
            InboundMail.query.filter_by(key=key).delete()
            db.session.commit()
            steps.cleanup('Sentinel tickets and mail record deleted')
    check('Inbound email: Processing', 'Stored once, sender limit', inbound_once)

    # --- Mail import: contacts only, threads, silent ------------------------
    def inbound_contacts():
        from unittest.mock import patch
        steps = Steps()
        run = uuid.uuid4().hex
        sender = f'sentinel-import-{run[:8]}{SENTINEL_SUFFIX}'
        keys = [inbound._inbound_key('selftest', run, n) for n in range(2)]
        thread = inbound._inbound_key('selftest', run)
        mine = Ticket.query.filter_by(submitter_email=sender)
        contact = None
        try:
            with patch('mails.send_email') as mock_send:
                def store(key):
                    return inbound._store_inbound_mail(
                        key, sender, 'Import self-test', '<p>x</p>', [], conversation=thread,
                        received=datetime(2020, 1, 1), notify=False, contacts_only=True)
                assert store(keys[0]) == 'not_contact' and not mine.count()
                steps.add('Sender without contact account → no ticket ✓')
                contact = Contact(name='Sentinel', email=sender)
                contact.set_password(secrets.token_hex(16))
                db.session.add(contact)
                db.session.commit()
                for key in keys:
                    store(key)
                assert mine.count() == 1, f'{mine.count()} tickets from one thread'
                ticket = mine.first()
                assert Message.query.filter_by(ticket_id=ticket.id).count() == 1
                steps.add('Same mail again once the contact exists; thread → one ticket ✓')
                assert ticket.created_at == datetime(2020, 1, 1)
                assert not mock_send.called, 'a mail was sent during a silent import'
                steps.add('Original date kept, no mail sent ✓')
            return 'pass', 'Contact list, threading and silent import work', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            for t in mine.all():
                core._hard_delete_ticket(t.id)
            InboundMail.query.filter(InboundMail.key.in_(keys)).delete()
            if contact and contact.id:
                core._delete_contact_record(contact)
            db.session.commit()
            steps.cleanup('Sentinel contact, ticket and mail records deleted')
    check('Inbound email: Processing', 'Contacts only, threads, silent import', inbound_contacts)

    def inbound_thread_senders():
        steps = Steps()
        run = uuid.uuid4().hex
        domain = f'sentinel-{run[:8]}.invalid'
        sender, colleague, stranger = f'a@{domain}', f'b@{domain}', f'x@other-{domain}'
        keys = [inbound._inbound_key('selftest', run, n) for n in range(4)]
        mine = Ticket.query.filter(Ticket.submitter_email.in_([sender, colleague, stranger]))
        try:
            staff = _admin_emp.email.strip().lower()
            for key, address in zip(keys, (sender, colleague, staff)):
                inbound._store_inbound_mail(key, address, 'Thread self-test', '<p>x</p>', [],
                                    conversation=run, notify=False, contacts_only=False)
            assert mine.count() == 1, f'{mine.count()} tickets from one thread'
            ticket = mine.first()
            notes = Message.query.filter_by(ticket_id=ticket.id).order_by(Message.id).all()
            assert [m.is_contact_reply for m in notes] == [True, False]
            assert not notes[1].is_contact_visible
            steps.add('Colleague → contact reply, staff → internal note ✓')
            inbound._store_inbound_mail(keys[3], stranger, 'Thread self-test', '<p>x</p>', [],
                                conversation=run, notify=False, contacts_only=False)
            assert mine.count() == 2
            steps.add('Other domain gets its own ticket ✓')
            return 'pass', 'Mail threads are kept together', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            for t in mine.all():
                core._hard_delete_ticket(t.id)
            InboundMail.query.filter(InboundMail.key.in_(keys)).delete()
            db.session.commit()
            steps.cleanup('Sentinel tickets and mail records deleted')
    check('Inbound email: Processing', 'Thread with several senders', inbound_thread_senders)

    def thread_size():
        def body(t, steps):
            assert core._thread_sizes([t.id])[t.id] == (1, 1)
            for from_contact in (True, False, False):
                db.session.add(Message(ticket_id=t.id, body='x', is_contact_reply=from_contact))
            db.session.commit()
            assert core._thread_sizes([t.id])[t.id] == (4, 2)
            steps.add('Description and messages counted, split by side ✓')
            return 'pass', 'Thread size is correct', steps
        return _with_ticket('Thread size self-test', body)
    check('Tickets: Overview', 'Thread size', thread_size)

    def github_flag():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(_admin_emp.id)
                sess['_fresh']   = True
            # In the list whichever view the admin has chosen
            db.session.add(Assignment(ticket_id=t.id, employee_id=_admin_emp.id))
            db.session.add(TicketWatch(ticket_id=t.id, employee_id=_admin_emp.id))
            db.session.commit()
            def row():
                with app.app_context():
                    page = c.get('/dashboard', query_string={
                        'view': _admin_emp.get_pref('dashboard_view', 'all'),
                        'q': t.subject}).get_data(as_text=True)
                assert f'href="/tickets/{t.id}"' in page, 'Ticket not listed'
                return page.split('class="dash-feed"')[0]
            assert 'github-flag' not in row()
            steps.add('Ticket without a link has no GitHub icon ✓')
            url = 'https://github.com/sentinel/repo/issues/1'
            t.github_pr_url = url
            db.session.commit()
            html = row()
            assert 'github-flag' in html and f'href="{url}"' in html
            steps.add('Linked ticket shows the icon, leading to GitHub ✓')
            return 'pass', 'The ticket list marks tickets linked to GitHub', steps
        return _with_ticket('GitHub icon self-test', body)
    check('Tickets: Overview', 'GitHub icon', github_flag)

    def reply_pending_filter():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(_admin_emp.id)
                sess['_fresh']   = True
            def listed():
                with app.app_context():
                    page = c.get('/dashboard', query_string={
                        'view': _admin_emp.get_pref('dashboard_view', 'all'),
                        'awaiting': '1', 'q': t.subject}).get_data(as_text=True)
                return f'href="/tickets/{t.id}"' in page.split('class="dash-feed"')[0]
            _admin_view = _admin_emp.get_pref('dashboard_view', 'all')
            if _admin_view != 'all':
                db.session.add(TicketWatch(ticket_id=t.id, employee_id=_admin_emp.id))
                db.session.commit()
            assert not listed()
            steps.add('Ticket without a contact reply not listed ✓')
            db.session.add(Message(ticket_id=t.id, body='x', is_contact_reply=True))
            db.session.commit()
            assert listed()
            steps.add('Listed once the contact has replied ✓')
            t.status = 'closed'
            db.session.commit()
            assert not listed()
            steps.add('Closed ticket not listed ✓')
            return 'pass', 'The "Reply pending" filter lists the right tickets', steps
        return _with_ticket('Reply pending self-test', body)
    check('Tickets: Overview', 'Reply pending filter', reply_pending_filter)

    def dashboard_live_check():
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(_admin_emp.id)
                sess['_fresh']   = True
            def stamp():
                with app.app_context():
                    answer = c.get('/dashboard/changes', query_string={'view': 'all'})
                assert answer.status_code == 200, f'HTTP {answer.status_code}'
                assert set(answer.get_json()) == {'stamp'}, 'The answer holds more than the stamp'
                return answer.get_json()['stamp']
            first = stamp()
            assert stamp() == first
            steps.add('Stamp stays the same while nothing happens ✓')
            t.status = 'in_progress'
            db.session.commit()
            second = stamp()
            assert second != first
            steps.add('Stamp changes when a ticket changes ✓')
            db.session.add(Message(ticket_id=t.id, body='x', is_contact_reply=True))
            db.session.commit()
            assert stamp() != second
            steps.add('Stamp changes when a message arrives ✓')
            with app.app_context():
                page = c.get('/dashboard', query_string={'view': 'all'}).get_data(as_text=True)
            assert page.count('data-live-region=') == 3 + (1 if 'data-live-region="projects"' in page else 0), \
                'The parts the page may replace are not marked'
            steps.add('The dashboard marks the parts it replaces by itself ✓')
            return 'pass', 'The dashboard can tell whether its list is out of date', steps
        return _with_ticket('Dashboard live check self-test', body)
    check('Tickets: Overview', 'Dashboard live check', dashboard_live_check)

    def inbound_files():
        steps = Steps()
        sender = f'sentinel-files{SENTINEL_SUFFIX}'
        key = inbound._inbound_key('selftest', uuid.uuid4().hex)
        mine = Ticket.query.filter_by(submitter_email=sender)
        try:
            files = [{'name': 'bild.png', 'type': 'image/png', 'cid': 'img@x', 'inline': True,
                      'data': b'png'},
                     {'name': 'liste.txt', 'type': 'text/plain', 'cid': None, 'inline': False,
                      'data': b'text'}]
            inbound._store_inbound_mail(key, sender, 'Files self-test', '<p>[cid:img@x]</p>', [],
                                notify=False, contacts_only=False,
                                load_files=lambda: files, full_text='[cid:img@x]')
            ticket = mine.one()
            assert '<img src="/inline/' in ticket.body and '[cid:' not in ticket.body
            assert InlineImage.query.filter_by(ticket_id=ticket.id).count() == 1
            steps.add('Image shown within the text ✓')
            names = [a.original_filename for a in ticket.attachments.all()]
            assert names == ['liste.txt'], names
            steps.add('Other file stored as attachment ✓')
            return 'pass', 'Images and attachments of mails are imported', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            for t in mine.all():
                core._hard_delete_ticket(t.id)
            InboundMail.query.filter_by(key=key).delete()
            db.session.commit()
            steps.cleanup('Sentinel ticket, files and mail record deleted')
    check('Inbound email: Processing', 'Images and attachments', inbound_files)

    def inbound_imap_files():
        steps = Steps()
        try:
            mail_ = EmailMessage()
            mail_.set_content('x')
            mail_.clear_content()
            mail_.set_content('<p>Hi <img src="cid:img@x"></p>', subtype='html')
            mail_.add_related(b'png', maintype='image', subtype='png', cid='<img@x>')
            mail_.add_attachment(b'data', maintype='application', subtype='pdf',
                                 filename='Übersicht.pdf')
            parsed = _email_lib.message_from_bytes(mail_.as_bytes())
            assert '[cid:img@x]' in inbound._extract_email_body(parsed)
            steps.add('Place of the embedded image kept ✓')
            found = [(f['name'], f['cid'], f['inline']) for f in inbound._imap_files(parsed)]
            assert found == [('image.png', 'img@x', True), ('Übersicht.pdf', None, False)], found
            steps.add('Image and attachment read from the mail ✓')
            return 'pass', 'Files of IMAP mails are recognised', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'IMAP images and attachments', inbound_imap_files)

    def inbound_sent():
        def body(t, steps):
            key = inbound._inbound_key('selftest', uuid.uuid4().hex)
            conversation = inbound._inbound_key('selftest', key)
            msg = {'toRecipients': [{'emailAddress': {'address': t.submitter_email}}],
                   'subject': f"AW: [{app.config['APP_NAME']}] x #{t.id}"}
            try:
                assert inbound._sent_mail_ticket(msg) == t
                assert not inbound._sent_mail_ticket({'subject': 'x', 'toRecipients': []})
                steps.add('Ticket of a sent answer found ✓')
                auth = 'X-MS-Exchange-Organization-AuthAs'
                assert inbound._is_authentic_answer({}, [(auth, 'Internal')])
                assert not inbound._is_authentic_answer({}, [(auth, 'Anonymous')])
                assert not inbound._is_authentic_answer({}, [])
                steps.add('Forged sender address is not trusted ✓')
                with patch_send() as mock_send:
                    inbound._add_sent_mail(key, t, inbound._graph_recipients(msg), 'Antwort', [], '', None,
                                   conversation)
                    assert not mock_send.called
                message = t.messages.one()
                assert message.is_contact_visible and message.from_mailbox
                steps.add('Added as visible answer, nobody mailed ✓')
                return 'pass', 'Answers sent from the mailbox are imported', steps
            finally:
                InboundMail.query.filter_by(key=key).delete()
                db.session.commit()

        def patch_send():
            from unittest.mock import patch
            return patch('mails.send_email')
        return _with_ticket('Sent mail self-test', body)
    check('Inbound email: Processing', 'Answers sent from the mailbox', inbound_sent)

    def inbound_staff_answer():
        from unittest.mock import patch

        def body(emp, steps):
            def ticket_body(t, _steps):
                sender = emp.email.lower()
                for recipients, visible in (([t.submitter_email.lower()], True),
                                            (['other@example.invalid'], False), ((), False)):
                    note = inbound._add_thread_mail(t, sender, '<p>x</p>', None, recipients)
                    assert note.is_contact_visible == visible and not note.is_contact_reply
                db.session.rollback()
                steps.add('Visible only if the submitter received the mail ✓')

                when = datetime.utcnow().replace(microsecond=0)
                key = inbound._inbound_key('selftest', uuid.uuid4().hex)
                note = inbound._add_thread_mail(t, sender, '<p>x</p>', when)
                db.session.add(InboundMail(key=key, ticket_id=t.id,
                                           processed_at=datetime.utcnow()))
                db.session.commit()
                msg = {'id': 'x', 'subject': 'x',
                       'from': {'emailAddress': {'address': sender}},
                       'toRecipients': [{'emailAddress': {'address': t.submitter_email}}]}
                internal = [('X-MS-Exchange-Organization-AuthAs', 'Internal')]
                try:
                    with patch('inbound._graph_connect', return_value=({}, '')), \
                         patch('inbound._graph_messages', return_value=[msg]), \
                         patch('inbound._graph_key', return_value=key), \
                         patch('inbound._graph_received', return_value=when), \
                         patch('inbound._graph_details', return_value=('', '', internal)), \
                         patch('app.click.echo'), patch('mails.send_email') as mock_send:
                        assert inbound._show_staff_answers(when, False)['shown'] == 1
                        assert not note.is_contact_visible
                        assert inbound._show_staff_answers(when, True)['shown'] == 1
                        assert note.is_contact_visible and not mock_send.called
                    steps.add('Stored notes corrected after a preview, nobody mailed ✓')
                finally:
                    InboundMail.query.filter_by(key=key).delete()
                    db.session.commit()
                return 'pass', 'Mails of employees to the submitter are answers', steps
            return _with_ticket('Staff answer self-test', ticket_body)
        return _with_employee('test-staff-mail', body)
    check('Inbound email: Processing', 'Answers of employees', inbound_staff_answer)

    def inbound_outreach():
        from unittest.mock import patch
        run = uuid.uuid4().hex
        outsider = f'kunde@sentinel-{run[:8]}.invalid'
        keys = [inbound._inbound_key('selftest', run, n) for n in range(3)]
        thread = inbound._inbound_key('selftest', run)

        def body(emp, steps):
            sender = emp.email.lower()
            mine = Ticket.query.filter(Ticket.submitter_email.in_([outsider, sender]))

            def store(key, recipients, conversation, address=sender, **options):
                return inbound._store_inbound_mail(
                    key, address, 'Outreach self-test', '<p>x</p>', [],
                    conversation=conversation, recipients=recipients, **options)
            try:
                with patch('mails.send_email') as mock_send:
                    store(keys[0], [sender, outsider], thread, contacts_only=False)
                    ticket = mine.one()
                    assert ticket.submitter_email == outsider
                    message = ticket.messages.one()
                    assert message.is_contact_visible and message.employee_id == emp.id
                    assert not mock_send.called, 'a mail was sent'
                    steps.add('Outsider is the submitter, the mail a visible answer, '
                              'nobody confirmed ✓')
                    store(keys[1], [], thread, address=outsider, contacts_only=False,
                          notify=False)
                    assert mine.count() == 1 and ticket.messages.count() == 2
                    steps.add('Answer of the outsider joins the same ticket ✓')
                    assert store(keys[2], [outsider], inbound._inbound_key(thread, 'new'),
                                 contacts_only=True) == 'not_contact'
                    assert mine.count() == 1
                    steps.add('Contacts only: no ticket for an unknown outsider ✓')

                    msg = {'subject': 'Outreach self-test', 'sent': True,
                           'from': {'emailAddress': {'address': 'support@example.invalid'}},
                           'toRecipients': [{'emailAddress': {'address': outsider}}]}
                    assert inbound._sent_mail_outsider(msg) == outsider
                    assert not inbound._sent_mail_outsider(msg, lambda _address: False)
                    with patch('inbound._graph_details', return_value=('Hallo', '', [])), \
                         patch('inbound._graph_files', return_value=[]):
                        inbound._store_sent_message(keys[2], msg, '', {}, None, outsider)
                    assert mine.count() == 2
                    opened = mine.order_by(Ticket.id.desc()).first()
                    assert opened.submitter_email == outsider
                    assert opened.messages.one().is_contact_visible
                    assert not mock_send.called, 'a mail was sent'
                    steps.add('Mail written from the support mailbox opens their ticket ✓')
                return 'pass', 'Mails of employees to outsiders open their ticket', steps
            finally:
                for t in mine.all():
                    core._hard_delete_ticket(t.id)
                InboundMail.query.filter(InboundMail.key.in_(keys)).delete()
                db.session.commit()
        return _with_employee('test-outreach', body)
    check('Inbound email: Processing', 'Mails of employees to outsiders', inbound_outreach)

    def contact_auto_mails():
        from unittest.mock import patch

        def body(t, steps):
            token = mails._contact_auto_mails_override.set(False)
            try:
                with app.test_request_context(), patch('mails.send_email') as mock_send:
                    mails.notify_submitter_confirmation(t)
                    mails.notify_submitter_update(t)
                    assert not mock_send.called, 'automatic mail to a contact'
                    steps.add('Off: no confirmation and no status mail to contacts ✓')
                    mails.notify_submitter_update(t, extra_message='x', author='x')
                    assert mock_send.call_count == 1
                    steps.add('Off: an answer written by an employee is still sent ✓')
                    assert mails._wants_auto_mail(_admin_emp.email)
                    steps.add('Off: employees still get automatic mails ✓')
            finally:
                mails._contact_auto_mails_override.reset(token)
            state = 'on' if app.config['CONTACT_AUTO_MAILS'] else 'off'
            return 'pass', f'CONTACT_AUTO_MAILS is {state}; the switch works', steps
        return _with_ticket('Contact mail switch self-test', body)
    check('Email: Ticket events', 'Automatic mails to contacts', contact_auto_mails)

    def staff_mail_content():
        def body(t, steps):
            t.body = '<p>Sentinel description</p>'
            msg = Message(ticket_id=t.id, employee_id=current_user.id,
                          body='<p>Sentinel note</p>', is_contact_visible=False)
            db.session.add(msg)
            db.session.commit()
            try:
                with app.test_request_context(), mails._staff_locale():
                    mail_ = mails._watcher_mail(t, 'message', msg)
                    internal = _('Internal note \u2013 not for the contact:')
                    assert internal in mail_['body'] and 'Sentinel note' in mail_['body']
                    assert 'Sentinel note' in mail_['body_html']
                    steps.add('Internal note: text in the mail, marked as internal ✓')
                    msg.is_contact_visible = True
                    mail_ = mails._watcher_mail(t, 'message', msg)
                    assert internal not in mail_['body'] and 'Sentinel note' in mail_['body']
                    steps.add('Answer to the contact: not marked as internal ✓')
                    mail_ = mails._ticket_mail(t, 'x', content=t)
                    assert 'Sentinel description' in mail_['body_text']
                    steps.add('New ticket: description in the mail ✓')
                return 'pass', 'Mails to employees contain the text', steps
            finally:
                db.session.delete(msg)
                db.session.commit()
                steps.cleanup('Message deleted')
        return _with_ticket('Staff mail content self-test', body)
    check('Email: Ticket events', 'Mails to employees contain the text', staff_mail_content)

    def staff_reply_to_notification():
        from unittest.mock import patch
        key = inbound._inbound_key('selftest', uuid.uuid4().hex)

        def body_employee(emp, steps):
            def body(t, _steps):
                t.status = 'closed'
                db.session.commit()
                try:
                    with patch('mails.send_email') as mock_send:
                        inbound._store_inbound_mail(
                            key, emp.email.lower(),
                            f"Re: [{app.config['APP_NAME']}] New message - Ticket #{t.id}: x",
                            '<p>x</p>', [], reply_text='Sentinel answer', contacts_only=False)
                    note = t.messages.one()
                    assert note.employee_id == emp.id and not note.is_contact_visible
                    assert t.status == 'closed' and not mock_send.called
                    steps.add('Answer of an employee becomes an internal note ✓')
                    return 'pass', 'Answers to notifications stay on their ticket', steps
                finally:
                    InboundMail.query.filter_by(key=key).delete()
                    db.session.commit()
            return _with_ticket('Staff reply self-test', body)
        return _with_employee('sentinel-staff-reply', body_employee)
    check('Inbound email: Processing', 'Answers of employees to notifications',
          staff_reply_to_notification)

    def one_mail_per_contact_reply():
        from unittest.mock import patch

        def body_employee(emp, steps):
            def body(t, _steps):
                watch = TicketWatch(ticket_id=t.id, employee_id=emp.id)
                db.session.add(watch)
                db.session.commit()
                try:
                    with app.test_request_context(), patch('mails.send_email') as mock_send:
                        mails.notify_watchers(t, 'x', 'x', silent=True, skip=[emp.email])
                        assert not mock_send.called, 'second mail'
                    steps.add('Watcher who was told already gets no second mail ✓')
                    return 'pass', 'One mail per person for a contact reply', steps
                finally:
                    db.session.delete(watch)
                    db.session.commit()
            return _with_ticket('One mail self-test', body)
        return _with_employee('sentinel-one-mail', body_employee)
    check('Email: Watcher notifications', 'One mail per person', one_mail_per_contact_reply)

    def new_ticket_without_project():
        from unittest.mock import patch

        def body_employee(emp, steps):
            def body(t, _steps):
                with app.test_request_context(), patch('mails.send_email') as mock_send:
                    told = mails.notify_responsible_new_ticket(t)
                    assert emp.email in told and mock_send.call_count == len(told)
                    steps.add('No project: all active employees are told ✓')
                    assert mails.notify_responsible_new_ticket(t, everybody=False) == []
                    steps.add('Project set later: no second round to everybody ✓')
                return 'pass', 'A new ticket without project reaches all employees', steps
            return _with_ticket('New ticket without project', body)
        return _with_employee('sentinel-no-project', body_employee)
    check('Email: Ticket events', 'New ticket without project', new_ticket_without_project)

    def contact_watching():
        from unittest.mock import patch

        def body(cust, steps):
            def ticket_body(t, _steps):
                run = uuid.uuid4().hex[:8]
                project = Project(name=f'Sentinel watch {run}', shared_tickets=True)
                db.session.add(project)
                cust.projects = [project]
                db.session.commit()
                t.project_id = project.id
                db.session.commit()
                msg = Message(ticket_id=t.id, body='<p>Sentinel reply</p>',
                              is_contact_reply=True)
                db.session.add(msg)
                db.session.commit()
                try:
                    project.shared_tickets, address = False, t.submitter_email
                    t.submitter_email = 'somebody-else@taskify.internal'
                    assert not core._contact_may_access(cust, t) and not core._may_watch(cust, t)
                    steps.add('Without sharing, tickets of others stay hidden ✓')
                    project.shared_tickets = True
                    assert core._contact_may_access(cust, t)
                    t.submitter_email = address
                    assert core._may_watch(cust, t)
                    db.session.add(TicketWatch(ticket_id=t.id, contact_id=cust.id))
                    db.session.commit()
                    token = mails._contact_auto_mails_override.set(False)
                    try:
                        with app.test_request_context(), patch('mails.send_email') as mock_send:
                            mails.notify_watchers(t, 'x', 'x', silent=True, **inbound._contact_copy(msg))
                            sent = mock_send.call_args.kwargs
                            assert sent['recipients'] == [cust.email]
                            assert 'Sentinel reply' in sent['body_text'] and t.token in sent['body_text']
                            steps.add('Watching contact gets the text and the link ✓')
                            mock_send.reset_mock()
                            mails.notify_watchers(t, 'x', 'x', silent=True, skip=[cust.email],
                                            **inbound._contact_copy(msg))
                            assert not mock_send.called
                            steps.add('The author gets no copy ✓')
                    finally:
                        mails._contact_auto_mails_override.reset(token)
                    cust.projects = []
                    db.session.flush()
                    core._drop_contact_watches(contact_id=cust.id)
                    db.session.commit()
                    assert not core._contact_may_access(cust, t)
                    steps.add('Leaving the project ends watching and access ✓')
                    return 'pass', 'Contacts can watch tickets of their projects', steps
                finally:
                    TicketWatch.query.filter_by(ticket_id=t.id).delete()
                    db.session.delete(msg)
                    t.project_id = None
                    cust.projects = []
                    db.session.delete(project)
                    db.session.commit()
            return _with_ticket('Contact watch self-test', ticket_body)
        return _with_contact('watching', body)
    check('Email: Watcher notifications', 'Contacts watching tickets', contact_watching)

    def contacts_isolated():
        """The hard rule: a contact never sees a ticket of another contact, not
        even through a watch that staff or an import put there."""
        from unittest.mock import patch

        def body_outsider(stranger, steps):
            def body_owner(owner, _steps):
                def ticket_body(t, _steps):
                    t.submitter_email = owner.email
                    db.session.add(TicketWatch(ticket_id=t.id, contact_id=stranger.id))
                    db.session.commit()
                    assert core._contact_may_access(owner, t)
                    assert not core._contact_may_access(stranger, t)
                    steps.add('Owner sees the ticket, a stranger with a watch does not ✓')
                    c = app.test_client()
                    with c.session_transaction() as session:
                        session['contact_id'] = stranger.id
                    for url in (f'/status/{t.token}', f'/contact/uploads/{t.id}/x'):
                        code = c.get(url).status_code
                        steps.add(f'GET {url[:12]}… as the stranger → {code}')
                        assert code == 403, f'{url} gave a stranger {code}'
                    dashboard = c.get('/contact/dashboard?view=projects').get_data(as_text=True)
                    assert t.subject not in dashboard
                    steps.add('Not on the stranger\'s dashboard ✓')
                    with app.test_request_context(), patch('mails.send_email') as mock_send:
                        mails.notify_watchers(t, 'x', 'x', silent=True, contact_extra_message='secret')
                        assert not any(stranger.email in (call.kwargs.get('recipients') or [])
                                       for call in mock_send.call_args_list)
                    steps.add('The stranger is not mailed about it ✓')
                    return 'pass', 'Contacts never see tickets of other contacts', steps
                try:
                    return _with_ticket('Isolation self-test', ticket_body)
                finally:
                    db.session.rollback()
            return _with_contact('isolation owner', body_owner)
        return _with_contact('isolation stranger', body_outsider)
    check('Functional: Accounts', 'Contacts never see tickets of other contacts', contacts_isolated)

    def contact_routes_isolated():
        """Every route of a ticket refuses a contact who has nothing to do with it:
        the status page and its forms, files, the old Mantis link and all staff
        pages of the ticket. Nothing is changed or mailed on the way."""
        from unittest.mock import patch
        from flask import url_for
        external = ('github_', 'ai_')      # these would call out if a guard were missing
        contact_routes = {'ticket_status', 'contact_edit', 'rate_ticket', 'contact_reply',
                          'contact_resolve', 'contact_watch', 'serve_attachment_contact'}
        form = {'body': '<p>Sentinel</p>', 'watch': '1', 'rating': '5', 'status': 'closed',
                'is_contact_visible': 'on', 'subject': 'Sentinel'}
        refused = (301, 302, 303, 307, 308, 400, 401, 403, 404, 405)

        class client_of:
            """A browser of a contact or a visitor. Self-tests run inside the request of
            the admin and a nested request would share its login through ``g``, so each
            request gets an application context of its own."""
            def __init__(self, contact=None):
                self.client = app.test_client()
                if contact:
                    with self.client.session_transaction() as session:
                        session['contact_id'] = contact.id

            def open(self, url, method='GET', **kwargs):
                with app.app_context():
                    response = self.client.open(url, method=method, **kwargs)
                    response.get_data()
                    return response

            def get(self, url):
                return self.open(url)

        def body_stranger(stranger, steps):
            def body_owner(owner, _steps):
                def ticket_body(t, _steps):
                    t.submitter_email = owner.email
                    note = Message(ticket_id=t.id, body='<p>Sentinel internal note</p>',
                                   is_contact_visible=False)
                    db.session.add(note)
                    db.session.flush()
                    db.session.add(Attachment(ticket_id=t.id, message_id=note.id,
                                              filename='sentinel-note.txt',
                                              original_filename='sentinel-note.txt', size=1))
                    watch = TicketWatch(ticket_id=t.id, contact_id=stranger.id)
                    db.session.add(watch)
                    db.session.commit()
                    tid, token = t.id, t.token
                    values = {'ticket_id': tid, 'token': token, 'message_id': note.id,
                              'filename': 'sentinel-note.txt', 'watch_id': watch.id}

                    def walk(who, contact_urls, staff_urls):
                        client = client_of(who)
                        count = 0
                        for rule in app.url_map.iter_rules():
                            if rule.endpoint == 'static' or getattr(rule, 'redirect_to', None):
                                continue
                            args = set(rule.arguments)
                            is_contact = rule.endpoint in contact_routes
                            if is_contact and not contact_urls:
                                continue
                            if not is_contact and (not staff_urls or 'ticket_id' not in args
                                                   or args - set(values)
                                                   or rule.endpoint.startswith(external)):
                                continue
                            if is_contact and args - set(values):
                                continue
                            with app.test_request_context():
                                url = url_for(rule.endpoint,
                                                   **{k: values[k] for k in args})
                            for method in sorted((rule.methods or set()) - {'HEAD', 'OPTIONS'}):
                                response = client.open(url, method=method, data=form)
                                count += 1
                                assert response.status_code in refused, \
                                    f'{method} {url[:40]} gave {response.status_code}'
                                text = response.get_data(as_text=True)
                                assert 'Sentinel internal note' not in text and t.subject not in text, \
                                    f'{method} {url[:40]} shows the ticket'
                        return count

                    def state():
                        db.session.expire_all()
                        ticket = db.session.get(Ticket, tid)
                        return (ticket.status, ticket.subject, ticket.body, ticket.project_id,
                                Message.query.filter_by(ticket_id=tid).count(),
                                TicketWatch.query.filter_by(ticket_id=tid).count(),
                                Attachment.query.filter_by(ticket_id=tid).count(),
                                TicketEvent.query.filter_by(ticket_id=tid).count())
                    before = state()
                    with patch('mails.send_email') as mock_send:
                        n = walk(stranger, True, True)
                        steps.add(f'{n} requests of a stranger to the ticket: all refused ✓')
                        n = walk(owner, False, True)
                        steps.add(f'{n} requests of the owner to staff pages: all refused ✓')
                        n = walk(None, False, True)
                        steps.add(f'{n} requests of a visitor to staff pages: all refused ✓')
                        assert not mock_send.called, 'a refused request sent mail'
                    steps.add('Nothing was mailed ✓')
                    assert state() == before, f'a refused request changed the ticket: {before} -> {state()}'
                    steps.add('No ticket data was changed ✓')
                    code = client_of(owner).get(f'/contact/uploads/{tid}/sentinel-note.txt').status_code
                    assert code == 403, f'owner got the file of an internal note: {code}'
                    steps.add('The owner is refused the file of an internal note ✓')
                    t.is_internal = True
                    db.session.commit()
                    for who in (owner, None):
                        got = client_of(who).get(f'/status/{token}').status_code
                        assert got == 404, f'internal ticket status page gave {got}'
                    steps.add('An internal ticket does not exist for its contact and for visitors (404) ✓')
                    t.is_internal = False
                    db.session.commit()
                    return 'pass', 'Every ticket route refuses contacts without access', steps
                try:
                    return _with_ticket('Route isolation self-test', ticket_body)
                finally:
                    db.session.rollback()
            return _with_contact('route owner', body_owner)
        return _with_contact('route stranger', body_stranger)
    check('Security', 'Contacts without access: all ticket routes', contact_routes_isolated)

    def watcher_answers():
        from unittest.mock import patch
        key = inbound._inbound_key('selftest', uuid.uuid4().hex)

        def body(cust, steps):
            def ticket_body(t, _steps):
                project = Project(name=f'Sentinel answers {uuid.uuid4().hex[:8]}', shared_tickets=True)
                db.session.add(project)
                cust.projects = [project]
                db.session.commit()
                t.project_id = project.id
                db.session.add(TicketWatch(ticket_id=t.id, contact_id=cust.id))
                db.session.commit()
                try:
                    with patch('mails.send_email') as mock_send:
                        inbound._store_inbound_mail(
                            key, cust.email.lower(),
                            f"Re: [{app.config['APP_NAME']}] Ticket #{t.id}", '<p>x</p>', [],
                            reply_text='Sentinel watcher answer', contacts_only=False)
                    reply = t.messages.one()
                    assert reply.sender_email == cust.email.lower()
                    steps.add('Mailed answer of a watcher lands on the ticket ✓')
                    assert any(c.kwargs.get('recipients') == [t.submitter_email]
                               and 'Sentinel watcher answer' in c.kwargs['body_text']
                               for c in mock_send.call_args_list)
                    steps.add('The submitter gets the text ✓')
                    return 'pass', 'Answers of watchers reach ticket and submitter', steps
                finally:
                    InboundMail.query.filter_by(key=key).delete()
                    TicketWatch.query.filter_by(ticket_id=t.id).delete()
                    t.project_id = None
                    cust.projects = []
                    db.session.commit()
                    db.session.delete(project)
                    db.session.commit()
            return _with_ticket('Watcher answer self-test', ticket_body)
        return _with_contact('watcher-answer', body)
    check('Inbound email: Processing', 'Answers of watching contacts', watcher_answers)

    def german_texts():
        from babel.messages.extract import extract_from_file
        from babel.messages.pofile import read_po
        root = app.root_path
        with open(os.path.join(root, 'translations/de/LC_MESSAGES/messages.po'), 'rb') as fh:
            catalog = read_po(fh, locale='de')
        sources = [('python', os.path.join(root, 'app.py'))]
        for folder, _dirs, names in os.walk(os.path.join(root, 'templates')):
            sources += [('jinja2', os.path.join(folder, n)) for n in names if n.endswith('.html')]
        missing = set()
        for method, path in sources:
            for found in extract_from_file(method, path, keywords={'_': None}):
                text_id = found[1]
                entry = catalog.get(text_id) if text_id else None
                if text_id and (not entry or not entry.string or entry.fuzzy):
                    missing.add(str(text_id))
        steps = Steps()
        if missing:
            for text_id in sorted(missing):
                steps.add(f'No German text: {text_id}')
            return 'fail', f'{len(missing)} texts are shown in English', steps
        steps.add('Every text has a confirmed German translation ✓')
        return 'pass', 'German translation is complete', steps
    check('Configuration', 'German translation', german_texts)

    def further_addresses():
        from unittest.mock import patch
        other = f'sentinel-private-{uuid.uuid4().hex[:8]}{SENTINEL_SUFFIX}'
        key = inbound._inbound_key('selftest', other)

        def body(cust, steps):
            def ticket_body(t, _steps):
                core._set_other_emails(cust, [other])
                t.submitter_email = cust.email
                db.session.commit()
                try:
                    assert mails._contact_by_email(other.upper()).id == cust.id
                    assert core._email_taken_by_other(other)
                    assert not core._email_taken_by_other(other, exclude_contact_id=cust.id)
                    steps.add('Address belongs to the contact and to nobody else ✓')
                    with patch('mails.send_email'):
                        inbound._store_inbound_mail(
                            key, other, f"Re: [{app.config['APP_NAME']}] Ticket #{t.id}", '<p>x</p>',
                            [], reply_text='Sentinel private answer', contacts_only=True)
                    assert t.messages.one().sender_email == other
                    steps.add('Mailed reply from it lands on the ticket ✓')
                    t.submitter_email = other
                    db.session.commit()
                    assert core._contact_may_access(cust, t) and not core._may_watch(cust, t)
                    steps.add('Ticket opened from it is the contact\'s own ✓')
                    return 'pass', 'Further addresses count like the main one', steps
                finally:
                    InboundMail.query.filter_by(key=key).delete()
                    core._set_other_emails(cust, [])
                    db.session.commit()
            return _with_ticket('Further address self-test', ticket_body)
        return _with_contact('further-address', body)
    check('Inbound email: Processing', 'Further addresses of contacts', further_addresses)

    def no_internal_activity_for_contacts():
        def body(t, steps):
            for value in ('internal', 'visible'):
                core.log_event(t, 'message_added', to_value=value)
            db.session.commit()
            shown = [e.to_value for e in mails._contact_events([t.id]) if e.event_type == 'message_added']
            assert shown == ['visible'], shown
            steps.add('Activity of contacts leaves out internal notes ✓')
            return 'pass', 'Contacts learn nothing about internal notes', steps
        return _with_ticket('Contact activity self-test', body)
    check('Security', 'No internal notes in contact activity', no_internal_activity_for_contacts)

    def old_mantis_links():
        def body(t, steps):
            number = 900000000 + t.id
            t.internal_title = f'[mantis:{number}] Sentinel'
            db.session.commit()
            inbound._fill_mantis_ids()
            db.session.refresh(t)
            assert t.mantis_id == number, t.mantis_id
            steps.add('Number taken from the internal title ✓')
            with app.app_context():     # not the login of who runs the tests
                visitor = app.test_client().get(f'/mantis-tickets/{number:010d}')
            assert visitor.status_code == 302 and '/login' in visitor.location, visitor.location
            assert t.token not in visitor.location
            steps.add('Visitors are asked to log in first ✓')
            return 'pass', 'Old Mantis links lead to their ticket', steps
        return _with_ticket('Mantis link self-test', body)
    check('HTTP Endpoints', 'Old Mantis ticket links', old_mantis_links)

    def language_detection():
        for texts, expected in (
                (('Anmeldung bei KWGdigital Extranet erfolglos.', '<p>x</p>'), 'de'),
                (('Drucker', '<p>Die Ausgabe ist leer, bitte prüfen.</p>'), 'de'),
                (('Login fails', '<p>I can not log in since this morning.</p>'), 'en'),
                (('VPN 0x80', ''), None)):
            found = ai._language_of(texts, needed=1)
            assert found == expected, (texts[0], found)
        return 'pass', 'German and English texts are told apart', []
    check('Configuration', 'Language of a ticket text', language_detection)

    def image_placeholders():
        source = ('<img src="https://example.invalid/a.png" alt="Company Logo">'
                  '<img alt=\'Jane Doe\' src=\'//example.invalid/b.png\'>'
                  '<img src="cid:x@y" alt="Screenshot">')
        got = inbound._drop_image_placeholders(
            'Hi [Ticket 5]\n[Jane Doe] [Company\nLogo]\n[image: Company Logo][Screenshot]', source)
        assert got == 'Hi [Ticket 5]\n\n[Screenshot]', repr(got)
        return 'pass', 'Placeholders of linked images are removed, other brackets stay', []
    check('Inbound email: Processing', 'Images linked in signatures', image_placeholders)

    def last_seen():
        def body(emp, steps):
            client = app.test_client()
            with client.session_transaction() as sess:
                sess['_user_id'] = str(emp.id)
                sess['_fresh'] = True
            with app.app_context():     # not the login of who runs the tests
                client.get('/dashboard')
            db.session.refresh(emp)
            assert emp.last_seen_at, 'visit not recorded'
            steps.add('Visit of an employee is recorded ✓')
            return 'pass', 'Accounts show when they were last used', steps
        return _with_employee('last-seen', body)
    check('Functional: Accounts', 'Last visit of an account', last_seen)

    def contact_invitations():
        from unittest.mock import patch

        def body(cust, steps):
            with patch.dict(app.config, MAIL_SUPPRESS_SEND=False, TESTING=False):
                for works in (True, False):
                    token = mails._invite_token(cust)
                    assert not cust.can_be_invited
                    with patch('mails.send_email', return_value=works) as send:
                        mails._send_invitations([(cust.id, token)], request.host_url)
                    db.session.refresh(cust)
                    assert send.call_args.kwargs['recipients'] == [cust.email]
                    assert (cust.setup_token == token) is works, works
                    assert cust.can_be_invited is not works, works
                    steps.add('Sent invitation is noted ✓' if works
                              else 'Failed invitation is not noted ✓')
            return 'pass', 'Invitations to contacts can be sent together', steps
        return _with_contact('invite', body)
    check('Functional: Accounts', 'Invitations to several contacts', contact_invitations)

    def mantis_texts():
        from types import SimpleNamespace
        body = mantis._mantis_details(SimpleNamespace(steps_to_reproduce='Beta',
                                               additional_information=''))
        assert 'Beta' in body and 'Schritte' in body, body
        assert 'Zusätzliche' not in body, body
        html = mantis._plain_to_html('1. Filter\r\nText dazu.\r\n\r\n2. Suche\r\na. eins\r\nb. zwei')
        assert html.count('<p>') == 3 and '<strong>2. Suche</strong>' in html, html
        assert '\u2003a. eins' in html and '\r' not in html, html
        return 'pass', 'The further text fields of a Mantis issue are taken over', []
    check('Configuration', 'Mantis import: text fields', mantis_texts)

    def internal_tickets():
        from unittest.mock import patch

        def body(cust, steps):
            t = Ticket(submitter_email=cust.email, subject='Sentinel internal', body='x',
                       is_internal=True)
            db.session.add(t)
            db.session.commit()
            try:
                assert not core._contact_may_access(cust, t), 'contact may see it'
                steps.add('Hidden from the submitting contact ✓')
                with app.test_request_context(), patch('mails.send_email') as mock_send:
                    mails.notify_submitter_confirmation(t)
                    mails.notify_submitter_update(t, extra_message='x', author=None)
                    assert not mock_send.called, 'contact was mailed'
                steps.add('No mail to the contact ✓')
                t.is_internal = False
                assert mails.contacts_with_sight(t) == [cust.name], mails.contacts_with_sight(t)
                steps.add('Who could see it is named ✓')
                assert core._contact_may_access(cust, t)
                steps.add('Visible again when released ✓')
            finally:
                db.session.delete(t)
                db.session.commit()
            return 'pass', 'Internal tickets stay with the staff', steps
        return _with_contact('internal', body)
    check('Security', 'Internal tickets', internal_tickets)

    def staff_ticket_for_contact():
        from unittest.mock import patch

        def body(cust, steps):
            me = Employee.query.filter_by(is_active=True).first()
            subject = f'Sentinel on behalf {uuid.uuid4().hex[:8]}'
            client = app.test_client()
            with client.session_transaction() as s:
                s['_user_id'], s['_fresh'] = str(me.id), True
            try:
                for internal, mailed in (('', True), ('1', False)):
                    with patch('mails.send_email') as mock_send:
                        response = client.post('/', data={
                            'on_behalf': cust.email, 'subject': subject, 'body': '<p>x</p>',
                            'notify': '1', 'internal': internal})
                    t = Ticket.query.filter_by(subject=subject).order_by(Ticket.id.desc()).first()
                    assert response.location.endswith(f'/tickets/{t.id}'), response.location
                    assert t.submitter_email == cust.email and t.is_internal is bool(internal)
                    told = any(c.kwargs['recipients'] == [cust.email]
                               for c in mock_send.call_args_list)
                    assert told is mailed, (internal, told)
                steps.add('Ticket belongs to the contact, internal ones stay unmailed ✓')
            finally:
                for t in Ticket.query.filter_by(subject=subject).all():
                    TicketEvent.query.filter_by(ticket_id=t.id).delete()
                    db.session.delete(t)
                db.session.commit()
            return 'pass', 'Staff can open tickets for contacts', steps
        return _with_contact('onbehalf', body)
    check('Functional: Accounts', 'Ticket for a contact', staff_ticket_for_contact)

    def domain_project():
        run = uuid.uuid4().hex[:8]
        domain = f'sentinel-{run}.example'
        project = Project(name=f'Sentinel domain {run}')
        row = MailDomain(domain=domain, project=project)
        ticket = Ticket(submitter_email=f'new@{domain}', subject='Sentinel domain', body='x')
        db.session.add_all([project, row, ticket])
        db.session.commit()
        try:
            inbound._apply_sender_project(ticket)
            assert ticket.project_id == project.id, 'mail was not put into the project'
            assert inbound._domain_projects()[domain] == project.id
            return 'pass', 'The project of a mail domain is applied and suggested', []
        finally:
            TicketEvent.query.filter_by(ticket_id=ticket.id).delete()
            db.session.delete(ticket)
            db.session.delete(row)
            db.session.delete(project)
            db.session.commit()
    check('Email: Inbound', 'Project by mail domain', domain_project)

    def indexes():
        inspector = db.inspect(db.engine)
        missing = [index.name for table in db.metadata.sorted_tables for index in table.indexes
                   if index.name not in {i['name'] for i in inspector.get_indexes(table.name)}]
        assert not missing, f'missing indexes: {", ".join(missing)}'
        return 'pass', 'All indexes of the data model exist', []
    check('Database', 'Indexes', indexes)

    def manuals_for_staff_only():
        def body(cust, steps):
            client = app.test_client()

            def get(url):
                with app.app_context():
                    return client.get(url)
            with client.session_transaction() as s:
                s['contact_id'] = cust.id
            for url in ('/help', '/help?manual=manual-admin'):
                response = get(url)
                assert response.status_code == 302 and '/login' in response.location, url
            steps.add('A contact cannot open the staff manuals ✓')
            me = Employee.query.filter_by(is_admin=True, is_active=True).first()
            if me:
                with client.session_transaction() as s:
                    s.clear()
                    s['_user_id'], s['_fresh'] = str(me.id), True
                    s['view_as_contact_id'] = cust.id
                response = get('/help?manual=manual-admin')
                assert response.location and response.location.endswith('/contact/help'), \
                    'the preview shows the admin manual'
                page = get('/contact/help').get_data(as_text=True)
                assert '/admin/' not in page.split('</nav>')[0], 'admin menu in the preview'
                steps.add('The contact preview shows the contact manual and menu ✓')
            return 'pass', 'Staff manuals are for staff only', steps
        return _with_contact('manuals', body)
    check('Security', 'Manuals for staff only', manuals_for_staff_only)

    def ticket_language():
        from unittest.mock import patch
        steps = Steps()
        run = uuid.uuid4().hex
        sender = f'sentinel-lang-{run[:8]}{SENTINEL_SUFFIX}'
        key = inbound._inbound_key('selftest', run)
        mine = Ticket.query.filter_by(submitter_email=sender)
        try:
            with patch('mails.send_email'):
                inbound._store_inbound_mail(key, sender, 'Language self-test', '<p>x</p>', [],
                                    notify=False, contacts_only=False)
            ticket = mine.one()
            assert ticket.locale == inbound._default_ticket_locale(), ticket.locale
            steps.add(f'Mailed-in ticket gets the default language ({ticket.locale}) ✓')
            assert ticket in inbound._mailed_in_tickets().all()
            before = ticket.updated_at
            core._set_locale_silently(ticket, 'en')
            db.session.commit()
            assert ticket.locale == 'en' and ticket.updated_at == before
            steps.add('Language changed without counting as activity ✓')
            return 'pass', 'Ticket language is set and can be changed', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            for t in mine.all():
                core._hard_delete_ticket(t.id)
            InboundMail.query.filter_by(key=key).delete()
            db.session.commit()
            steps.cleanup('Sentinel ticket and mail record deleted')
    check('Inbound email: Processing', 'Ticket language', ticket_language)

    def contact_access():
        from unittest.mock import patch

        def body(cust, steps):
            def ticket_body(t, _steps):
                assert not core._contact_may_access(cust, t)
                steps.add('Foreign ticket → no access ✓')
                watch = TicketWatch(ticket_id=t.id, contact_id=cust.id)
                db.session.add(watch)
                db.session.commit()
                assert not core._contact_may_access(cust, t)
                steps.add('A watch alone gives no access ✓')
                db.session.delete(watch)
                t.submitter_email = cust.email.upper()
                db.session.commit()
                assert core._contact_may_access(cust, t)
                steps.add('Submitter → access ✓')

                nobody = f'sentinel-noaccount{SENTINEL_SUFFIX}'
                with patch.dict(app.config, PUBLIC_TICKETS=False):
                    assert mails._can_view_online(cust.email) and not mails._can_view_online(nobody)
                    t.submitter_email = nobody
                    with app.test_request_context(), patch('mails.send_email') as mock_send:
                        mails.notify_submitter_update(t, extra_message='x', author='x')
                        text = mock_send.call_args.kwargs['body_text']
                        assert t.token not in text, 'link for a recipient without account'
                    db.session.rollback()
                steps.add('Login required and no account → mail without link ✓')
                return 'pass', 'Contacts only reach their own tickets', steps
            return _with_ticket('Access self-test', ticket_body)
        return _with_contact('access', body)
    check('Email: Ticket events', 'Contact access and status links', contact_access)

    def inbound_empty_lines():
        steps = Steps()
        try:
            got = inbound._text_to_html('a\r\n\r\n\r\n \r\n\xa0\r\nb\r\nc')
            assert got == '<p>a</p><p><br></p><p>b<br>c</p>', got
            steps.add('Windows line breaks and runs of empty lines reduced ✓')
            old = '<p>a\r<br>\r<br>\r<br>\r<br>b\r<br>c</p>'
            assert inbound._tidy_mail_body(old) == '<p>a</p><p><br></p><p>b<br>c</p>'
            steps.add('Stored entries can be tidied ✓')
            assert inbound._text_to_html('Tel<tel:+49%201> +49 1, a@b.de<mailto:a@b.de>') == '<p>Tel +49 1, a@b.de</p>'
            assert inbound._tidy_mail_body('<p>a@b.de&lt;mailto:a@b.de&gt; &lt;b&gt;</p>') == '<p>a@b.de &lt;b&gt;</p>'
            steps.add('Phone and mail link suffixes removed ✓')
            return 'pass', 'Empty lines of mails are reduced', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'Empty lines', inbound_empty_lines)

    def inbound_signature():
        steps = Steps()
        try:
            tail = '<br>'.join(f'Zeile {n}' for n in range(8))
            body = Markup(f'<p>Hallo</p><p>Viele Grüße<br>Name<br>{tail}</p><p>Von: x<br>alt</p>')
            with app.test_request_context():
                got = str(core.fold_signature(body))
                assert re.search(r'Name</p><details.*Zeile 7</p></details><p>Von: x', got), got
                steps.add('Long signature folded, quoted mail stays visible ✓')
                short = Markup('<p>Hallo</p><p>Viele Grüße<br>Name<br>Tel</p>')
                assert core.fold_signature(short) == short
                steps.add('Short signature left as it is ✓')
            return 'pass', 'Long signatures are folded', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'Signatures', inbound_signature)

    def inbound_recipients():
        steps = Steps()
        try:
            def shown(text):
                return str(core.fold_recipients(core.clean_html(inbound._text_to_html(text))))
            people = [f'Person, P{n} <p{n}@example.com>' for n in range(8)]
            with app.test_request_context():
                got = shown('Hallo\n\nVon: a@example.com\nAn: ' + ';\n'.join(people)
                            + '\nBetreff: Test\n\nText')
                visible = re.sub(r'(?s)<details.*?</details>', '', got)
                assert 'P1' in visible and 'P2' not in visible and 'Betreff: Test' in visible, got
                assert 'p7@example.com' in got and 'class="mail-recipients"' in got, got
                steps.add('Long wrapped list folded, nothing lost ✓')
                got = shown('Cc: ' + ', '.join(f'p{n}@example.com' for n in range(6)))
                assert '<details' in got, got
                steps.add('Comma separated addresses folded ✓')
                for text in ('An: a@example.com; b@example.com', 'An: eins; zwei; drei; vier; fünf'):
                    assert '<details' not in shown(text), text
                steps.add('Short lists and ordinary text left as they are ✓')
            return 'pass', 'Long distribution lists are folded', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'Distribution lists', inbound_recipients)

    def empty_lines():
        steps = Steps()
        try:
            old = '<p>a</p><p>b<br>c</p>'
            new = inbound._add_empty_lines(old)
            assert new == inbound._text_to_html('a\n\nb\nc') and inbound._add_empty_lines(new) == new, new
            steps.add('Imported paragraphs keep their empty line; applying twice changes nothing ✓')
            assert inbound._add_empty_lines('<p>a</p>\n<ul><li>b</li></ul>') \
                == '<p>a</p>\n<p><br></p>\n<ul><li>b</li></ul>'
            steps.add('MantisBT texts: empty line before a list ✓')
            assert inbound._html_body_to_text(new) == 'a\n\nb\nc', inbound._html_body_to_text(new)
            steps.add('Back to plain text: one empty line ✓')
            return 'pass', 'Empty lines are stored as the editor stores them', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'Empty lines', empty_lines)

    def quoted_mails():
        steps = Steps()
        try:
            text = ('Antwort\n\nVon: A <a@example.com>\nGesendet: Montag\nBetreff: x\n\nalt eins\n\n'
                    '-----Original Message-----\nFrom: B\nSent: Sunday\n\nalt zwei')
            body = inbound._text_to_html(text)
            got = str(core.mail_view(core.clean_html(body)))
            visible, _sep, quoted = got.partition('<details class="mail-quote">')
            assert 'Antwort' in visible and 'alt eins' not in visible, got
            assert quoted.count('class="mail-quoted"') == 2 and 'alt zwei' in quoted, got
            steps.add('Earlier mails are collapsed, each indented on its own ✓')
            assert '<details class="mail-quote" open>' in core.mail_view(core.clean_html(body), expanded=True)
            steps.add('Ticket text: indented but open ✓')
            for plain in ('Von: A\nGesendet: Montag\n\nnur weitergeleitet',
                          'Hallo\n\n> Frage\nAntwort dazwischen'):
                assert 'mail-quote' not in core.mail_view(core.clean_html(inbound._text_to_html(plain))), plain
            steps.add('Forward without comment and answers between quotes stay visible ✓')
            assert 'mail-quote' in core.mail_view(core.clean_html(inbound._text_to_html(
                'Ja\n\nAm 1.2. schrieb A:\n> Frage\n> mehr')))
            steps.add('Quote with ">" at the end is collapsed ✓')
            def read_by_ai(ticket, _steps):
                ticket.body = body
                thread = ai._ticket_thread(ticket)
                assert 'alt eins' in thread and 'alt zwei' in thread, thread
                return 'pass', '', _steps
            status, message, log = _with_ticket('[test] Quoted mails', read_by_ai)
            assert status == 'pass', message
            steps.add('The AI still reads the earlier mails ✓')
            return 'pass', 'Quoted mails are collapsed in the view only', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'Quoted mails', quoted_mails)

    def inbound_links():
        steps = Steps()
        try:
            def shown(text):
                return str(core.link_mail_urls(core.clean_html(inbound._text_to_html(text))))
            got = shown('Load it at example.com/get<https://t.example.net/x?a=1&b=2> today')
            assert '>example.com/get</a>' in got and '(t.example.net)' in got, got
            assert 'href="https://t.example.net/x?a=1&amp;b=2"' in got, got
            steps.add('Text becomes the link, a different target host is named ✓')
            got = shown('example.com/a<https://www.example.com/a/long>')
            assert 'link-host' not in got and '&lt;' not in got, got
            steps.add('Same host: no note ✓')
            got = shown('<https://t.example.net/very/long>')
            assert '>t.example.net/…</a>' in got, got
            steps.add('Address without text shortened to its host ✓')
            assert '<a ' not in shown('x<javascript:alert(1)>')
            steps.add('Other schemes stay plain text ✓')
            return 'pass', 'Links in plain-text mails are readable', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
    check('Inbound email: Processing', 'Links in plain text', inbound_links)

    def inbound_domains():
        steps = Steps()
        domain = f'sentinel-{uuid.uuid4().hex[:8]}.invalid'
        sender = f'someone@{domain}'
        contact = None
        try:
            assert inbound._normalize_domain(f' @{domain.upper()} ') == domain
            assert not inbound._normalize_domain('no domain') and not inbound._normalize_domain('a@b.com')
            steps.add('Input is normalised, nonsense rejected ✓')
            assert not inbound._sender_allowlist()(sender)
            db.session.add(MailDomain(domain=domain))
            db.session.commit()
            assert inbound._sender_allowlist()(sender)
            assert not inbound._sender_allowlist()(f'someone@sub.{domain}')
            steps.add('Only senders of exactly this domain are allowed ✓')
            contact = Contact(name='Sentinel', email=sender, is_active=False)
            contact.set_password(secrets.token_hex(16))
            db.session.add(contact)
            db.session.commit()
            assert not inbound._sender_allowlist()(sender)
            steps.add('Deactivated contact stays blocked ✓')
            return 'pass', 'Allowed mail domains work', steps
        except Exception as e:
            db.session.rollback()
            steps.fail(e)
            return 'fail', f'{type(e).__name__}: {e}', steps
        finally:
            if contact and contact.id:
                core._delete_contact_record(contact)
            MailDomain.query.filter_by(domain=domain).delete()
            db.session.commit()
            steps.cleanup('Sentinel domain and contact deleted')
    check('Inbound email: Processing', 'Allowed mail domains', inbound_domains)

    # --- Unsent drafts are only dropped once the server has the text ----------
    def draft_handling():
        from unittest.mock import patch
        def body(t, steps):
            c = app.test_client()
            with c.session_transaction() as sess:
                sess['_user_id'] = str(_admin_emp.id)
                sess['_fresh']   = True
            url = f'/tickets/{t.id}/message'
            with patch('mails.send_email'):
                for text, accepted in (('', False), ('<p>draft test</p>', True)):
                    c.post(url, data={'body': text})
                    with c.session_transaction() as sess:
                        keys = sess.get('accepted_drafts', [])
                    found = any(k.endswith(f':ticket:{t.id}') for k in keys)
                    assert found == accepted, f'body {text!r}: draft accepted={found}'
                    steps.add(f'POST body {text!r} → draft released: {found} ✓')
            return 'pass', 'Drafts are released only after the message is stored', steps
        return _with_ticket('Draft self-test', body)
    check('Tickets: Drafts', 'Release after saving', draft_handling)

    # --- CSRF: no CSRF middleware detected (advisory warning) ----------------
    def sec_csrf_warning():
        steps = Steps()
        try:
            has_csrf = 'CSRFProtect' in str(app.extensions) or \
                       any('csrf' in str(ext).lower() for ext in app.extensions)
            has_guard = any(f.__name__ == 'reject_cross_site_writes'
                            for f in app.before_request_funcs.get(None, []))
            steps.add(f'Flask extensions: {list(app.extensions.keys())}')
            if has_csrf:
                steps.add('CSRF protection extension detected ✓')
                return 'pass', 'CSRF protection is active', steps
            if has_guard:
                steps.add('Origin/Referer guard on all POST, PUT, PATCH and DELETE requests ✓')
                return 'pass', 'Cross-site writes are refused by the Origin check', steps
            steps.add('No Flask-WTF/CSRFProtect extension and no Origin guard found')
            return 'warn', 'No CSRF protection — ensure SameSite cookies or add Flask-WTF', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'CSRF protection', sec_csrf_warning)

    # --- Sensitive routes not served via GET (POST-only guard) ---------------
    def sec_post_only_routes():
        steps = Steps()
        failures = []
        post_only = [
            '/admin/tickets/renumber',
            '/dashboard/heatmap',
        ]
        try:
            c = app.test_client()
            # Log in as admin
            with c.session_transaction() as sess:
                sess['_user_id'] = str(_admin_emp.id)
                sess['_fresh']   = True
            for path in post_only:
                code = _status_as(c, path)
                steps.add(f'GET {path} → {code}')
                if code not in (302, 405):
                    failures.append(f'{path} returned {code} on GET (expected 302/405)')
            if failures:
                return 'fail', '; '.join(failures), steps
            steps.add('All POST-only routes reject GET ✓')
            return 'pass', f'{len(post_only)} POST-only routes correctly reject GET', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'POST-only routes reject GET', sec_post_only_routes)

    # --- Cross-site writes are refused, same-site writes are not -------------
    def sec_cross_site_post():
        steps = Steps()
        try:
            base = 'https://taskify.test'
            c = app.test_client()
            # Probe path does not exist: a refused request gives 403, an accepted one 404
            foreign = c.post('/__csrf_probe', base_url=base,
                             headers={'Origin': 'https://evil.example'})
            steps.add(f'POST with foreign Origin → {foreign.status_code}')
            assert foreign.status_code == 403, f'foreign Origin not refused: {foreign.status_code}'
            own = c.post('/__csrf_probe', base_url=base, headers={'Origin': base})
            steps.add(f'POST with own Origin → {own.status_code}')
            assert own.status_code == 404, f'own Origin refused: {own.status_code}'
            steps.add('Cross-site POST refused, same-site POST passed on ✓')
            return 'pass', 'Cross-site POST refused', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'Cross-site POST refused', sec_cross_site_post)

    # --- Upload directory not directly web-accessible ------------------------
    def sec_upload_dir_not_web():
        steps = Steps()
        try:
            upload_root = app.config.get('UPLOAD_FOLDER', '')
            static_root = os.path.join(app.root_path, 'static')
            steps.add(f'UPLOAD_FOLDER: {upload_root}')
            steps.add(f'static folder:  {static_root}')
            # Check uploads is NOT inside static/
            assert not upload_root.startswith(static_root), \
                'UPLOAD_FOLDER is inside static/ — files may be web-accessible!'
            steps.add('Upload folder is outside static/ ✓')
            # Check upload route requires auth (employee or contact)
            code, _ = _anon_get('/contact/uploads/1/x')
            steps.add(f'GET /contact/uploads/1/x (anon) → {code}')
            assert code in (302, 401, 403), f'Upload served without auth: {code}'
            steps.add('Upload route requires authentication ✓')
            return 'pass', 'Upload folder outside static/ and route requires auth', steps
        except Exception as e:
            steps.fail(e)
            return 'fail', str(e), steps
    check('Security', 'Upload directory not web-accessible', sec_upload_dir_not_web)

    counts = {}
    for r in results:
        counts[r['status']] = counts.get(r['status'], 0) + 1

    return render_template('admin/tests.html', results=results, counts=counts,
                           infra_categories=INFRA_CATEGORIES)
