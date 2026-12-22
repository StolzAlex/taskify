"""Tests of the app from outside: python -m unittest

They use a database and upload folder of their own, never read .env and cannot
reach the network. After an intended change of routes, commands or mails, renew
the snapshot with: UPDATE_SNAPSHOT=1 python -m unittest
"""
import json
import os
import re
import shutil
import socket
import tempfile
import unittest
import uuid
from datetime import datetime, timedelta
from pathlib import Path

SNAPSHOT = Path(__file__).with_name('snapshot.json')
# Only fails because there is no mail server here
EXPECTED_FAILURES = {('Email', 'SMTP connectivity')}
_SETTINGS = ('AI_', 'APP_', 'AWS_', 'AZURE_', 'DATABASE_URL', 'GITHUB_', 'GRAPH_', 'IMAP_',
             'INBOUND_', 'MAIL_', 'MANTIS_', 'NEW_TICKET_', 'PUBLIC_', 'TASKIFY_', 'CONTACT_',
             'CUSTOMER_')


def _no_network(*_args, **_kwargs):
    raise ConnectionRefusedError(111, 'Connection refused (tests have no network)')


def _load_app(folder):
    """Import the app cut off from everything this machine is configured for."""
    socket.socket.connect = socket.socket.connect_ex = _no_network
    for name in list(os.environ):
        if name.startswith(_SETTINGS):
            del os.environ[name]
    os.environ.update(DATABASE_URL=f'sqlite:///{folder}/test.db', MAIL_SUPPRESS_SEND='true',
                      SECRET_KEY='only-for-tests-' + 'x' * 32)
    import dotenv
    dotenv.load_dotenv = lambda *args, **kwargs: False
    import config
    config.Config.UPLOAD_FOLDER = os.path.join(folder, 'uploads')
    import app
    return app


FOLDER = tempfile.mkdtemp(prefix='taskify-test-')
taskify = _load_app(FOLDER)
app, db = taskify.app, taskify.db

from flask import template_rendered                      # noqa: E402
from flask_mail import email_dispatched                  # noqa: E402
from models import (Assignment, Attachment, Contact, ContactEmail, Employee, InlineImage, Message, Project, Ticket,  # noqa: E402
                    TicketEvent, TicketWatch)


def tearDownModule():
    shutil.rmtree(FOLDER, ignore_errors=True)


def _snapshot(key, value):
    """Compare ``value`` with what is recorded under ``key``."""
    recorded = json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else {}
    if os.environ.get('UPDATE_SNAPSHOT'):
        recorded[key] = value
        SNAPSHOT.write_text(json.dumps(recorded, indent=1, ensure_ascii=False, sort_keys=True) + '\n')
    return recorded.get(key)


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True, AI_PROVIDER='ollama', AI_BASE_URL='http://127.0.0.1:9')
        with app.app_context():
            admin = Employee(username='admin', email='admin@example.invalid', is_admin=True,
                             ai_enabled=True)
            admin.set_password('x' * 12)
            db.session.add(admin)
            db.session.commit()
            project = Project(name='Testprojekt')
            contact = Contact(name='Kunde', email='kunde@example.invalid',
                                created_by_id=admin.id)
            contact.set_password('x' * 12)
            contact.projects.append(project)
            db.session.add(contact)
            db.session.commit()
            ticket = Ticket(submitter_email=contact.email, subject='Testticket', body='<p>x</p>',
                            project_id=project.id)
            db.session.add(ticket)
            db.session.commit()
            cls.admin_id, cls.contact_id = admin.id, contact.id
            cls.ticket_id, cls.token = ticket.id, ticket.token

    def client(self, **session_values):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(session_values)
        return client

    def admin(self):
        return self.client(_user_id=str(self.admin_id), _fresh=True)

    def test_routes_and_commands(self):
        for key, value in (
                ('routes', sorted(f'{r.rule} {r.endpoint} {",".join(sorted(r.methods or ()))}'
                                  for r in app.url_map.iter_rules())),
                ('commands', sorted(app.cli.commands)),
                ('before_request', [f.__name__ for f in app.before_request_funcs.get(None, [])]),
                ('template_names', sorted([*app.jinja_env.globals, *app.jinja_env.filters]))):
            self.assertEqual(_snapshot(key, value), value, key)

    def test_pages_render(self):
        t, token = self.ticket_id, self.token
        pages = {
            'anonymous': (self.client(), ['/login', '/healthz']),
            'contact': (self.client(contact_id=self.contact_id),
                         ['/', '/contact/dashboard', f'/status/{token}', '/contact/help']),
            'admin': (self.admin(), ['/', '/dashboard', f'/tickets/{t}', '/search?q=Test', '/help',
                                     '/settings/ai', '/admin/employees', '/admin/mail-domains',
                                     '/admin/mail-test', '/admin/mantis-sync', '/admin/tests',
                                     '/manager/contacts']),
        }
        app.config['AI_ENABLED'] = True
        for who, (client, urls) in pages.items():
            for url in urls:
                with self.subTest(who=who, url=url):
                    self.assertEqual(client.get(url).status_code, 200)

    def test_contacts_never_see_tickets_of_other_contacts(self):
        """The hard rule: a contact sees their own tickets and, if the project
        shares its tickets, those of that project; nothing else, not even through
        a watch that staff or an import put there."""
        subject = 'Geheimes-Ticket-XYZ'
        with app.app_context():
            project = db.session.get(Ticket, self.ticket_id).project
            owner = Contact(name='Eigner', email='eigner@example.invalid',
                             created_by_id=self.admin_id)
            owner.set_password('x' * 12)
            outsider = Contact(name='Fremder', email='fremder@other.invalid',
                                created_by_id=self.admin_id)
            outsider.set_password('x' * 12)
            mate = Contact(name='Kollege', email='kollege@example.invalid',
                            created_by_id=self.admin_id)
            mate.set_password('x' * 12)
            other_project = Project(name='Anderes Projekt', shared_tickets=True)
            owner.projects.append(project)
            mate.projects.append(project)
            outsider.projects.append(other_project)
            db.session.add_all([owner, outsider, mate, other_project])
            db.session.commit()
            ticket = Ticket(submitter_email=owner.email, subject=subject, body='<p>x</p>',
                            project_id=project.id)
            db.session.add(ticket)
            db.session.commit()
            visible = Message(ticket_id=ticket.id, body='<p>sichtbar</p>', is_contact_visible=True)
            attachment = Attachment(ticket_id=ticket.id, filename='nothing.txt',
                                    original_filename='nothing.txt', size=1)
            db.session.add_all([visible, attachment])
            db.session.commit()
            ids = dict(owner=owner.id, outsider=outsider.id, mate=mate.id)
            ticket_id, token = ticket.id, ticket.token
            project_id, other_id = project.id, other_project.id

        def sees(who, **checks):
            client = self.client(contact_id=ids[who])
            status = client.get(f'/status/{token}').status_code
            dashboard = client.get('/contact/dashboard?view=projects').get_data(as_text=True)
            dashboard += client.get('/contact/dashboard?q=Geheimes').get_data(as_text=True)
            files = client.get(f'/contact/uploads/{ticket_id}/nothing.txt').status_code
            reply = client.post(f'/status/{token}/reply', data={'body': '<p>hi</p>'}).status_code
            return status, subject in dashboard, files, reply

        try:
            with app.app_context():
                # staff puts the outsider on as watcher, as an import could do
                self.admin().post(f'/tickets/{ticket_id}/watchers/add',
                                  data={'contact_id': ids['outsider']})
                self.assertIsNone(TicketWatch.query.filter_by(
                    ticket_id=ticket_id, contact_id=ids['outsider']).first(),
                    'staff must not make a stranger a watcher')
                db.session.add(TicketWatch(ticket_id=ticket_id, contact_id=ids['outsider']))
                db.session.commit()
            self.assertEqual(sees('owner')[:2], (200, True))
            status, listed, files, reply = sees('outsider')
            self.assertEqual((status, listed, reply), (403, False, 403), 'stranger with a watch')
            self.assertEqual(files, 403)
            # same project, but it does not share: the colleague sees nothing either
            status, listed, files, reply = sees('mate')
            self.assertEqual((status, listed, files, reply), (403, False, 403, 403), 'colleague')
            # the project shares its tickets: now, and only now, the colleague sees it
            with app.app_context():
                db.session.get(Project, project_id).shared_tickets = True
                db.session.commit()
            status, listed, files, reply = sees('mate')
            self.assertEqual((status, listed), (200, True), 'colleague of a sharing project')
            self.assertEqual(sees('outsider')[:3], (403, False, 403), 'stranger of another project')
        finally:
            with app.app_context():
                taskify._hard_delete_ticket(ticket_id)
                db.session.get(Project, project_id).shared_tickets = False
                for who in ids.values():
                    c = db.session.get(Contact, who)
                    c.projects.clear()
                    db.session.delete(c)
                db.session.delete(db.session.get(Project, other_id))
                db.session.commit()

    def run_self_tests(self, ai, lang=None):
        app.config['AI_ENABLED'] = ai
        results, mails = [], []

        def rendered(sender, template, context, **extra):
            if template.name == 'admin/tests.html':
                results.extend(context['results'])

        def sent(sender, message, **extra):
            mails.append(re.sub(r'#\d+', '#N', message.subject))

        client = self.admin()
        if lang:
            with client.session_transaction() as session:
                session['lang'] = lang
        with template_rendered.connected_to(rendered, app), email_dispatched.connected_to(sent):
            self.assertEqual(client.post('/admin/tests').status_code, 200)
        failed = {(r['category'], r['name']): r['message'] for r in results if r['status'] == 'fail'}
        self.assertEqual(set(failed), EXPECTED_FAILURES, failed)
        if lang:          # names and mails are compared in the default language only
            return
        key = 'self_tests_with_ai' if ai else 'self_tests_without_ai'
        checks = sorted(f"{r['status']} | {r['category']} | {r['name']}" for r in results)
        self.assertEqual(_snapshot(key, checks), checks)
        # a stand-in put in the wrong place would let a test send its mails
        self.assertEqual(_snapshot(key + '_mails', sorted(mails)), sorted(mails))

    def test_self_tests_in_german(self):
        # an admin reads the page in their own language: no check may depend on it
        self.run_self_tests(ai=True, lang='de')

    def test_self_tests_without_ai(self):
        self.run_self_tests(ai=False)

    def test_self_tests_with_ai(self):
        self.run_self_tests(ai=True)


class IsolationTest(unittest.TestCase):
    """The hard rule, checked over every route instead of a hand-picked few: a
    contact never sees, changes or is mailed about a ticket of another contact.

    The three layers: ``test_every_route_*`` walk the whole URL map (a route that
    is not classified below makes the test fail, so a new route cannot slip
    through unchecked), ``test_ticket_routes_*`` hit all contact routes of a ticket
    as everyone who must not reach it, and ``test_no_leak_*`` read what the
    pages, counters and mails say."""

    # Routes everybody may open, with or without a login: no ticket data
    PUBLIC = {'submit', 'auth_github', 'auth_github_callback', 'healthz', 'robots_txt', 'login',
              'setup', 'setup_password', 'set_language', 'contact_login', 'static',
              'serve_inline_image'}
    # Contact pages without a ticket in the address: own data only (see test_no_leak_*)
    CONTACT_PAGES = {'contact_dashboard', 'contact_help', 'contact_logout'}
    # Contact routes of one ticket, reached by token or number: the guard is the access check
    TICKET_BOUND = {'ticket_status', 'contact_edit', 'rate_ticket', 'contact_reply',
                    'contact_resolve', 'contact_watch', 'serve_attachment_contact', 'mantis_ticket'}
    REDIRECTS = (301, 302, 303, 307, 308)

    @classmethod
    def setUpClass(cls):
        app.config.update(TESTING=True, PUBLIC_TICKETS=True, AI_ENABLED=True, AI_PROVIDER='ollama',
                          AI_BASE_URL='http://127.0.0.1:9')
        cls.ids = ids = {}
        with app.app_context():
            def employee(name, **flags):
                e = Employee(username=f'iso-{name}', email=f'iso-{name}@example.invalid', **flags)
                e.set_password('x' * 12)
                db.session.add(e)
                db.session.flush()
                return e

            admin = employee('admin', is_admin=True, ai_enabled=True)
            staff = employee('staff', ai_enabled=True)
            manager = employee('manager', is_manager=True)
            p_own, p_other, p_shared = (Project(name=f'iso-{n}') for n in ('own', 'other', 'shared'))
            p_shared.shared_tickets = True
            db.session.add_all([p_own, p_other, p_shared])
            db.session.flush()

            def contact(name, project):
                c = Contact(name=name, email=f'{name.lower()}@iso.invalid', created_by_id=admin.id)
                c.set_password('x' * 12)
                c.projects.append(project)
                db.session.add(c)
                db.session.flush()
                return c

            owner = contact('Eigner', p_own)
            mate = contact('Kollege', p_own)          # same project, which does not share
            stranger = contact('Fremder', p_other)
            share1 = contact('Teiler', p_shared)      # the project shares its tickets
            share2 = contact('Mitleser', p_shared)

            def ticket(subject, who, project, **kw):
                t = Ticket(submitter_email=who.email, subject=subject, project_id=project.id,
                           body=f'<p>Text zu {subject}</p>', **kw)
                db.session.add(t)
                db.session.flush()
                os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], str(t.id)), exist_ok=True)
                return t

            def attach(t, message, name):
                db.session.add(Attachment(ticket_id=t.id, message_id=message.id if message else None,
                                          filename=name, original_filename=name, size=3))
                Path(app.config['UPLOAD_FOLDER'], str(t.id), name).write_text('abc')

            t = ticket('Geheim-Betreff-Eigner', owner, p_own, mantis_id=4711)
            hidden = ticket('Geheim-Betreff-Intern', owner, p_own, mantis_id=4712, is_internal=True)
            shared = ticket('Geheim-Betreff-Geteilt', share1, p_shared)
            done = ticket('Geheim-Betreff-Erledigt', owner, p_own, status='resolved')
            hidden_shared = ticket('Geheim-Betreff-Intern-Geteilt', share1, p_shared,
                                   is_internal=True)
            own_stranger = ticket('Eigenes-Ticket-Fremder', stranger, p_other)
            visible = Message(ticket_id=t.id, body='<p>Geheim-Antwort-Sichtbar</p>',
                              is_contact_visible=True)
            note = Message(ticket_id=t.id, body='<p>Geheim-Notiz-Intern</p>',
                           is_contact_visible=False)
            db.session.add_all([visible, note])
            db.session.flush()
            attach(t, None, 'ticket.txt')
            attach(t, visible, 'visible.txt')
            attach(t, note, 'internal.txt')
            attach(hidden, None, 'hidden.txt')
            watch = TicketWatch(ticket_id=t.id, contact_id=stranger.id)   # as an import could do
            db.session.add(watch)
            image = InlineImage(id=uuid.uuid4().hex, ticket_id=t.id, ext='png')
            db.session.add(image)
            Path(app.config['UPLOAD_FOLDER'], str(t.id), 'inline').mkdir(exist_ok=True)
            Path(app.config['UPLOAD_FOLDER'], str(t.id), 'inline', f'{image.id}.png').write_bytes(b'x')
            t.body += f'<p><img src="/inline/{image.id}.png"></p>'
            db.session.commit()
            ids.update(admin=admin.id, staff=staff.id, manager=manager.id, owner=owner.id,
                       mate=mate.id, stranger=stranger.id, share1=share1.id, share2=share2.id,
                       p_own=p_own.id, p_other=p_other.id, p_shared=p_shared.id, ticket=t.id,
                       hidden=hidden.id, shared=shared.id, done=done.id, hidden_shared=hidden_shared.id, own_stranger=own_stranger.id,
                       visible=visible.id, note=note.id, watch=watch.id, image=image.id)
            cls.tokens = dict(ticket=t.token, hidden=hidden.token, shared=shared.token,
                              done=done.token, hidden_shared=hidden_shared.token)
        cls.secrets = ('Geheim-Betreff-Eigner', 'Geheim-Betreff-Intern', 'Geheim-Betreff-Geteilt',
                       'Geheim-Betreff-Erledigt', 'Geheim-Betreff-Intern-Geteilt',
                       'Geheim-Antwort-Sichtbar', 'Geheim-Notiz-Intern', image.id)

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            for key in ('ticket', 'hidden', 'shared', 'done', 'hidden_shared', 'own_stranger'):
                taskify._hard_delete_ticket(cls.ids[key])
            for key in ('owner', 'mate', 'stranger', 'share1', 'share2'):
                c = db.session.get(Contact, cls.ids[key])
                c.projects.clear()
                db.session.delete(c)
            for key in ('p_own', 'p_other', 'p_shared'):
                db.session.delete(db.session.get(Project, cls.ids[key]))
            for key in ('admin', 'staff', 'manager'):
                db.session.delete(db.session.get(Employee, cls.ids[key]))
            db.session.commit()

    def setUp(self):
        app.config.update(PUBLIC_TICKETS=True, AI_ENABLED=True)

    def client(self, who):
        c = app.test_client()
        with c.session_transaction() as session:
            if who in ('admin', 'staff', 'manager'):
                session.update(_user_id=str(self.ids[who]), _fresh=True)
            elif who != 'anonymous':
                session['contact_id'] = self.ids[who]
        return c

    def state(self):
        """Everything a request of a contact could have changed."""
        with app.app_context():
            return [sorted(rows) for rows in (
                [(x.id, x.subject, x.body, x.status, x.project_id, x.is_internal, x.submitter_email,
                  x.satisfaction_rating) for x in Ticket.query],
                [(x.id, x.ticket_id, x.body, x.is_contact_visible) for x in Message.query],
                [(x.id, x.ticket_id, x.employee_id, x.contact_id) for x in TicketWatch.query],
                [(x.id, x.ticket_id, x.filename) for x in Attachment.query],
                [(x.id, x.name, x.email, x.is_active, tuple(sorted(p.id for p in x.projects)))
                 for x in Contact.query],
                [(x.id, x.username, x.is_admin, x.is_manager, x.is_active) for x in Employee.query],
                [(x.id, x.name, x.shared_tickets) for x in Project.query],
                [(x.id,) for x in TicketEvent.query])]

    # --- walking the URL map -------------------------------------------------------------

    FORM = {'body': '<p>Eingeschleust</p>', 'watch': '1', 'rating': '5', 'status': 'closed',
            'subject': 'Eingeschleust', 'is_contact_visible': 'on', 'internal': '1', 'q': 'Geheim'}

    def routes(self):
        for rule in app.url_map.iter_rules():
            if rule.endpoint == 'static' or getattr(rule, 'redirect_to', None):
                continue
            yield rule, sorted(m for m in (rule.methods or ()) if m not in ('HEAD', 'OPTIONS'))

    def url(self, rule, ticket='ticket'):
        ids = self.ids
        values = {'ticket_id': ids[ticket], 'token': self.tokens[ticket], 'message_id': ids['note'],
                  'watch_id': ids['watch'], 'mantis_id': 4711 if ticket == 'ticket' else 4712,
                  'filename': {'ticket': 'internal.txt', 'hidden': 'hidden.txt'}.get(ticket, 'x'),
                  'lang': 'de', 'rest': 'x', 'task_id': 'x', 'cust_id': ids['owner'],
                  'emp_id': ids['admin'], 'project_id': ids['p_own'],
                  'image_id': ids['image'], 'ext': 'png'}
        missing = set(rule.arguments) - set(values)
        self.assertFalse(missing, f'{rule.rule}: give the isolation test values for {missing}')
        with app.test_request_context():
            from flask import url_for
            return url_for(rule.endpoint, **{k: values[k] for k in rule.arguments})

    def assert_no_secret(self, response, where):
        text = response.get_data(as_text=True)
        for secret in self.secrets:
            self.assertNotIn(secret, text, f'{where} shows {secret}')

    def test_every_route_is_classified_and_refuses_contacts(self):
        """Every route that is not on the contact or public lists belongs to the staff.
        Contacts and anonymous visitors must get nothing from it and change nothing. A new
        route lands here by default: classify it at the top of this class if contacts
        are meant to use it, and then test it like the ticket routes below."""
        known = self.PUBLIC | self.CONTACT_PAGES | self.TICKET_BOUND
        before = self.state()
        walked = 0
        for who in ('anonymous', 'stranger', 'owner', 'mate'):
            client = self.client(who)
            for rule, methods in self.routes():
                if rule.endpoint in known:
                    continue
                for method in methods:
                    url = self.url(rule)
                    with self.subTest(who=who, method=method, url=url):
                        r = client.open(url, method=method, data=self.FORM)
                        walked += 1
                        self.assertIn(r.status_code, (*self.REDIRECTS, 400, 401, 403, 404, 405),
                                      'a contact got into a staff route')
                        if r.status_code in self.REDIRECTS:
                            self.assertRegex(r.location, r'^(https?://localhost)?/(login|contact/|$)',
                                             'redirected somewhere else than to the login')
                        self.assert_no_secret(r, url)
        self.assertGreater(walked, 200)
        self.assertEqual(self.state(), before, 'a request of a contact changed data')

    def test_every_route_is_known(self):
        """Names that no longer exist must leave the lists, so that they do not hide a route
        which is later given the same name."""
        endpoints = {rule.endpoint for rule, _ in self.routes()}
        stale = (self.PUBLIC | self.CONTACT_PAGES | self.TICKET_BOUND) - endpoints - {'static'}
        self.assertEqual(stale, set())

    # --- the contact routes of a ticket --------------------------------------------------

    def test_ticket_routes_refuse_everyone_without_access(self):
        before = self.state()
        cases = {   # ticket -> who must not get in (anonymous only where a token is no access)
            'ticket': ('stranger', 'mate', 'share1', 'share2'),
            'hidden': ('anonymous', 'owner', 'stranger', 'mate', 'share1', 'share2'),
            'shared': ('anonymous-no-public', 'owner', 'mate', 'stranger'),
            'hidden_shared': ('anonymous', 'owner', 'stranger', 'share1', 'share2'),
            'done': ('stranger', 'mate', 'share1', 'share2'),    # no 400 here: it can be rated
        }
        for ticket, viewers in cases.items():
            for who in viewers:
                client = self.client(who.split('-')[0])
                app.config['PUBLIC_TICKETS'] = not who.endswith('no-public')
                for rule, methods in self.routes():
                    if rule.endpoint not in self.TICKET_BOUND:
                        continue
                    for method in methods:
                        url = self.url(rule, ticket)
                        with self.subTest(ticket=ticket, who=who, method=method, url=url):
                            r = client.open(url, method=method, data=self.FORM)
                            if r.status_code in self.REDIRECTS:   # only to the login
                                self.assertRegex(r.location, r'^(https?://localhost)?/login')
                            else:
                                self.assertIn(r.status_code, (403, 404) if ticket == 'done'
                                              else (400, 403, 404))
                            self.assert_no_secret(r, url)
        app.config['PUBLIC_TICKETS'] = True
        self.assertEqual(self.state(), before, 'a request without access changed data')

    def test_ticket_routes_serve_those_with_access(self):
        """The other side: the checks above must not simply refuse everything."""
        def get(who, url):
            return self.client(who).get(url).status_code
        t, s = self.tokens['ticket'], self.tokens['shared']
        tid, sid = self.ids['ticket'], self.ids['shared']
        self.assertEqual(get('owner', f'/status/{t}'), 200)
        self.assertEqual(get('anonymous', f'/status/{t}'), 200)    # the token is the access
        self.assertEqual(get('owner', f'/contact/uploads/{tid}/ticket.txt'), 200)
        self.assertEqual(get('owner', f'/contact/uploads/{tid}/visible.txt'), 200)
        self.assertEqual(get('owner', f'/contact/uploads/{tid}/internal.txt'), 403,
                         'file of an internal note')
        self.assertEqual(get('share2', f'/status/{s}'), 200)       # the project shares
        self.assertEqual(get('owner', f'/status/{s}'), 403)
        self.assertEqual(get('owner', '/mantis-tickets/4711'), 302)
        self.assertEqual(get('owner', '/mantis-tickets/4712'), 404, 'internal ticket')
        page = self.client('owner').get(f'/status/{t}').get_data(as_text=True)
        self.assertIn('Geheim-Antwort-Sichtbar', page)
        self.assertNotIn('Geheim-Notiz-Intern', page, 'internal note on the status page')

    # --- what pages, counters and mails say ----------------------------------------------

    def test_no_leak_in_contact_pages_and_counters(self):
        """Lists, filters, search words, pages and the counters of the portal show the
        own tickets and, where a project shares, those of the project: nothing else."""
        ids = self.ids
        names = {'ticket': 'Geheim-Betreff-Eigner', 'done': 'Geheim-Betreff-Erledigt',
                 'shared': 'Geheim-Betreff-Geteilt'}
        # who -> (tickets they may list, tickets they may name, (open, closed) of the counters)
        expected = {
            'owner': ({'ticket', 'done'}, {'ticket', 'done'}, (1, 1)),
            'mate': (set(), set(), (0, 0)),
            'stranger': ({'own_stranger'}, set(), (1, 0)),
            'share1': ({'shared'}, {'shared'}, (1, 0)),
            'share2': ({'shared'}, {'shared'}, (0, 0)),
        }
        queries = ['', 'view=all', 'view=awaiting', 'view=closed', 'view=projects', 'status=all',
                   'show_closed=1', 'status=open', 'status=resolved', 'q=Geheim', 'q=Notiz',
                   'q=Geheim&view=projects&status=all', 'view=projects&project_id=%(p_own)s',
                   'view=projects&project_id=%(p_shared)s', 'view=projects&project_id=%(p_other)s',
                   'project_id=%(p_own)s', 'page=2', 'page=0', 'view=groups',
                   'q=%(ticket)s', 'q=iso.invalid', 'q=Eigner@iso.invalid']
        seen = []

        def captured(sender, template, context, **extra):
            if template.name == 'contact/dashboard.html':
                seen.append(context)
        template_rendered.connect(captured, app)
        try:
            for who, (listable, named, counters) in expected.items():
                client = self.client(who)
                allowed = {names[k] for k in named if k in names}
                for query in queries:
                    url = '/contact/dashboard?' + query % ids
                    with self.subTest(who=who, url=url):
                        seen.clear()
                        r = client.get(url)
                        if r.status_code in self.REDIRECTS:       # a page after the last one
                            self.assertRegex(r.location, r'/contact/dashboard')
                            continue
                        self.assertEqual(r.status_code, 200)
                        text = r.get_data(as_text=True)
                        for secret in self.secrets:
                            if secret not in allowed:
                                self.assertNotIn(secret, text, f'{who} sees {secret}')
                        shown = {t.id for t in seen[-1]['tickets']}
                        self.assertLessEqual(shown, {ids[k] for k in listable})
                        stats = seen[-1]['stats']
                        self.assertEqual((stats['open'], stats['closed']), counters)
                        self.assertLessEqual(stats['awaiting_reply'], stats['open'])
                        self.assertLessEqual(seen[-1]['pagination'].total, len(listable))
                for url in ('/contact/help', '/'):
                    with self.subTest(who=who, url=url):
                        text = client.get(url).get_data(as_text=True)
                        for secret in self.secrets:
                            self.assertNotIn(secret, text, f'{url} shows {secret} to {who}')
        finally:
            template_rendered.disconnect(captured, app)

    def test_no_leak_when_a_project_stops_sharing(self):
        ids = self.ids
        with app.app_context():
            db.session.get(Project, ids['p_shared']).shared_tickets = False
            db.session.commit()
        try:
            url = f"/status/{self.tokens['shared']}"
            self.assertEqual(self.client('share2').get(url).status_code, 403)
            self.assertEqual(self.client('share1').get(url).status_code, 200, 'the submitter')
            page = self.client('share2').get('/contact/dashboard?view=projects&status=all')
            self.assertNotIn('Geheim-Betreff-Geteilt', page.get_data(as_text=True))
            self.assertEqual(self.client('share2').get(
                f"/contact/uploads/{ids['shared']}/x").status_code, 403)
        finally:
            with app.app_context():
                db.session.get(Project, ids['p_shared']).shared_tickets = True
                db.session.commit()

    def test_no_leak_in_mails(self):
        """Nobody without access is mailed about a ticket, however they came to be a
        watcher, and no contact gets an internal note."""
        ids, mails = self.ids, []

        def dispatched(sender, message, **extra):
            mails.append(message)
        email_dispatched.connect(dispatched, app)
        with app.app_context():
            ticket = Ticket(submitter_email='eigner@iso.invalid', subject='Mail-Betreff-Eigner',
                            body='<p>x</p>', project_id=ids['p_own'])
            shared = Ticket(submitter_email='teiler@iso.invalid', subject='Mail-Betreff-Geteilt',
                            body='<p>x</p>', project_id=ids['p_shared'])
            db.session.add_all([ticket, shared])
            db.session.flush()
            for t, who in ((ticket, ('stranger', 'mate', 'share2')), (shared, ('share2', 'stranger'))):
                for key in who:
                    db.session.add(TicketWatch(ticket_id=t.id, contact_id=ids[key]))
            db.session.commit()
            tid, sid, token = ticket.id, shared.id, ticket.token
        try:
            admin = self.client('admin')
            for ticket_id in (tid, sid):
                admin.post(f'/tickets/{ticket_id}/message',
                           data={'body': '<p>Mail-Antwort-Sichtbar</p>', 'is_contact_visible': 'on'})
                admin.post(f'/tickets/{ticket_id}/message', data={'body': '<p>Mail-Notiz-Intern</p>'})
                admin.post(f'/tickets/{ticket_id}/status', data={'status': 'in_progress'})
            owner = self.client('owner')
            owner.post(f'/status/{token}/reply', data={'body': '<p>Mail-Antwort-Kontakt</p>'})
        finally:
            email_dispatched.disconnect(dispatched, app)
            with app.app_context():
                taskify._hard_delete_ticket(tid)
                taskify._hard_delete_ticket(sid)
        to = lambda *keys: {m for m in mails                       # noqa: E731
                            if {r.lower() for r in m.recipients} & {f'{k}@iso.invalid' for k in keys}}
        self.assertTrue(to('eigner'), 'the submitter is told (else this test proves nothing)')
        self.assertTrue(to('mitleser'), 'a project mate of a sharing project is told')
        for message in to('fremder', 'kollege'):
            self.fail(f'mail to someone without access: {message.recipients} {message.subject!r}')
        for message in to('mitleser'):
            self.assertNotIn('Mail-Betreff-Eigner', message.subject + (message.body or ''),
                             'a mate of another project learns of a foreign ticket')
        for message in to('eigner'):
            self.assertNotIn('Mail-Betreff-Geteilt', message.subject + (message.body or ''))
        for message in to('eigner', 'teiler', 'mitleser'):
            text = (message.body or '') + (message.html or '')
            self.assertNotIn('Mail-Notiz-Intern', text, f'internal note mailed to {message.recipients}')


class SeparationTest(unittest.TestCase):
    """Script and style live in files of ``static/``, not in the pages.

    The pages that are still to be moved are listed in ``PENDING``. The list is a
    ratchet: it may only shrink. A page that is clean must leave it (second test),
    a page that is not on it must be clean (first test). Data for the scripts goes
    into ``<script type="application/json">`` blocks: they are data, not code."""

    TEMPLATES = Path(__file__).resolve().parent.parent / 'templates'
    STATIC = Path(__file__).resolve().parent.parent / 'static'
    # Mail programs ignore external style sheets: these stay inline
    KEEP_INLINE = {'mail/layout.html'}
    PENDING = set()
    SCRIPT = re.compile(r'<script\b(?![^>]*\bsrc=)(?![^>]*type="application/json")[^>]*>', re.I)
    OTHER = (re.compile(r'<style\b', re.I), re.compile(r'\sstyle\s*=\s*["\']', re.I),
             re.compile(r'\son[a-z]{3,}\s*=\s*["\']', re.I), re.compile(r'javascript:', re.I))

    def inline_code(self, path):
        text = (self.TEMPLATES / path).read_text()
        found = [m.group(0) for m in self.SCRIPT.finditer(text)]
        for pattern in self.OTHER:
            found += [m.group(0) for m in pattern.finditer(text)]
        return found

    def pages(self):
        return sorted(str(p.relative_to(self.TEMPLATES)) for p in self.TEMPLATES.rglob('*.html'))

    def test_pages_hold_no_script_or_style(self):
        for page in self.pages():
            if page in self.PENDING or page in self.KEEP_INLINE:
                continue
            with self.subTest(page=page):
                self.assertEqual(self.inline_code(page), [],
                                 f'{page}: move it to static/ (data goes into a JSON block)')

    def test_pending_list_only_holds_pages_that_still_need_work(self):
        for page in sorted(self.PENDING):
            with self.subTest(page=page):
                self.assertTrue((self.TEMPLATES / page).exists(), f'{page} does not exist')
                self.assertTrue(self.inline_code(page), f'{page} is clean: remove it from PENDING')

    def test_static_files_named_in_pages_exist(self):
        named = re.compile(r"""url_for\(\s*['"]static['"]\s*,\s*filename\s*=\s*['"]([^'"{}]+)['"]""")
        seen = set()
        for page in self.pages():
            for name in named.findall((self.TEMPLATES / page).read_text()):
                seen.add(name)
                with self.subTest(page=page, file=name):
                    self.assertTrue((self.STATIC / name).is_file(), f'static/{name} is missing')
        self.assertIn('common.js', seen)

    def json_blocks(self, html):
        blocks = re.findall(r'<script type="application/json" id="(\w+)">(.*?)</script>', html, re.S)
        return {name: json.loads(body) for name, body in blocks}

    def test_data_blocks_are_valid_json(self):
        from flask import render_template
        client = app.test_client()
        base = self.json_blocks(client.get('/login').get_data(as_text=True))
        self.assertEqual(set(base['baseData']), {'passwordMessages', 'draftsAccepted'})
        self.assertEqual(set(base['baseData']['passwordMessages']),
                         {'length', 'upper', 'lower', 'digit', 'special'})
        self.assertIsInstance(base['baseData']['draftsAccepted'], list)
        with app.test_request_context('/setup-password/x'):
            page = render_template('setup_password.html', user=Employee(username='x', email='x@x.invalid'))
            data = self.json_blocks(page)
            self.assertTrue(data['pageData']['mismatch'])
            self.assertIn('baseData', data)
        with app.test_request_context('/setup'):
            self.assertIn('baseData', self.json_blocks(render_template('setup.html')))

    def test_texts_in_data_blocks_follow_the_language(self):
        client = app.test_client()
        client.get('/set_language/de')
        data = self.json_blocks(client.get('/login').get_data(as_text=True))
        self.assertEqual(data['baseData']['passwordMessages']['length'],
                         'Das Passwort muss mindestens 12 Zeichen lang sein.')

    def test_busy_pages_hand_their_data_to_the_scripts(self):
        """Dashboard, new ticket and status page: what their scripts need arrives in #pageData."""
        app.config.update(AI_ENABLED=True, PUBLIC_TICKETS=True)
        with app.app_context():
            admin = Employee(username='sep-admin', email='sep-admin@example.invalid',
                             is_admin=True, ai_enabled=True)
            admin.set_password('x' * 12)
            ticket = Ticket(submitter_email='sep@example.invalid', subject='Sep', body='<p>x</p>')
            db.session.add_all([admin, ticket])
            db.session.commit()
            admin_id, token = admin.id, ticket.token
        try:
            c = app.test_client()
            with c.session_transaction() as session:
                session.update(_user_id=str(admin_id), _fresh=True)
            dash = self.json_blocks(c.get('/dashboard').get_data(as_text=True))['pageData']
            self.assertEqual(set(dash['overdue']), {'url', 'view', 'project', 'texts'})
            self.assertTrue(dash['overdue']['texts']['unassigned'])
            new = self.json_blocks(c.get('/').get_data(as_text=True))['pageData']
            self.assertEqual(set(new), {'placeholder', 'draftKey', 'domainProjects', 'ai', 'aiTexts'})
            self.assertEqual(set(new['ai']), {'description', 'subject'})
            status = self.json_blocks(c.get(f'/status/{token}').get_data(as_text=True))['pageData']
            self.assertEqual(set(status), {'placeholder', 'draftKey', 'ai', 'aiTexts'})
            self.assertEqual(set(status['aiTexts']), {'stop', 'thinking', 'error', 'close'})
            app.config['AI_ENABLED'] = False
            self.assertIsNone(self.json_blocks(c.get('/dashboard').get_data(as_text=True))['pageData']['overdue'])
            self.assertIsNone(self.json_blocks(c.get('/').get_data(as_text=True))['pageData']['ai'])
        finally:
            app.config['AI_ENABLED'] = True
            with app.app_context():
                taskify._hard_delete_ticket(db.session.query(Ticket).filter_by(token=token).one().id)
                db.session.delete(db.session.get(Employee, admin_id))
                db.session.commit()

    def test_ticket_page_hands_its_data_to_the_script(self):
        """The staff ticket page: addresses, texts and the draft key arrive in #pageData."""
        app.config.update(AI_ENABLED=True, PUBLIC_TICKETS=True)
        with app.app_context():
            admin = Employee(username='sep-admin2', email='sep-admin2@example.invalid',
                             is_admin=True, ai_enabled=True)
            admin.set_password('x' * 12)
            ticket = Ticket(submitter_email='sep2@example.invalid', subject='Sep2', body='<p>x</p>')
            db.session.add_all([admin, ticket])
            db.session.commit()
            admin_id, ticket_id = admin.id, ticket.id
        try:
            c = app.test_client()
            with c.session_transaction() as session:
                session.update(_user_id=str(admin_id), _fresh=True)
            data = self.json_blocks(c.get(f'/tickets/{ticket_id}').get_data(as_text=True))['pageData']
            self.assertEqual(set(data), {'placeholder', 'draftKey', 'ticketId', 'githubTexts',
                                         'ai', 'aiTexts'})
            self.assertEqual(data['ticketId'], ticket_id)
            self.assertEqual(set(data['githubTexts']), {'searching', 'noResults', 'failed', 'selectRepo'})
            self.assertEqual(set(data['ai']), {'urls', 'texts', 'summaryActions'})
            self.assertEqual(set(data['ai']['urls']),
                             {'reply', 'summary', 'repo', 'project', 'github', 'title'})
            self.assertIn('reply', data['ai']['summaryActions'])
            self.assertEqual(set(data['ai']['summaryActions']),   # an open, unassigned ticket
                             {'reply', 'in_progress', 'resolve', 'close', 'take'})
            app.config['AI_ENABLED'] = False
            self.assertIsNone(self.json_blocks(c.get(f'/tickets/{ticket_id}').get_data(as_text=True))['pageData']['ai'])
        finally:
            app.config['AI_ENABLED'] = True
            with app.app_context():
                taskify._hard_delete_ticket(ticket_id)
                db.session.delete(db.session.get(Employee, admin_id))
                db.session.commit()

    def test_contacts_page_hands_its_data_to_the_script(self):
        """The contacts page: mail domain suggestions and the invite question arrive in #pageData."""
        with app.app_context():
            admin = Employee(username='sep-admin3', email='sep-admin3@example.invalid', is_admin=True)
            admin.set_password('x' * 12)
            db.session.add(admin)
            db.session.commit()
            admin_id = admin.id
        try:
            c = app.test_client()
            with c.session_transaction() as session:
                session.update(_user_id=str(admin_id), _fresh=True)
            data = self.json_blocks(c.get('/manager/contacts').get_data(as_text=True))['pageData']
            self.assertEqual(set(data), {'domainProjects', 'inviteQuestion'})
            self.assertIsInstance(data['domainProjects'], dict)
            self.assertTrue(data['inviteQuestion'])
        finally:
            with app.app_context():
                db.session.delete(db.session.get(Employee, admin_id))
                db.session.commit()

    def test_confirm_texts_survive_quotes_in_attributes(self):
        """A confirmation text with a double quote ends up whole in its data attribute (not cut off)."""
        from html.parser import HTMLParser
        from markupsafe import Markup

        class Attrs(HTMLParser):
            def __init__(self):
                super().__init__()
                self.found = []

            def handle_starttag(self, tag, attrs):
                self.found += [v for k, v in attrs if k.startswith('data-confirm')]

        # what Jinja's gettext hands over: literal text unescaped, variables escaped
        html = app.jinja_env.from_string('<form data-confirm-submit="{{ text|plain }}"></form>').render(
            text=Markup('Delete project "%(name)s"?') % {'name': 'O\'Neil "Q" & Co'})
        parser = Attrs()
        parser.feed(html)
        self.assertEqual(parser.found, ['Delete project "O\'Neil "Q" & Co"?'])
        with app.app_context():
            admin = Employee(username='sep-admin4', email='sep-admin4@example.invalid', is_admin=True)
            admin.set_password('x' * 12)
            project = Project(name='Quote "Q" Project')
            db.session.add_all([admin, project])
            db.session.commit()
            admin_id, project_id = admin.id, project.id
        try:
            c = app.test_client()
            with c.session_transaction() as session:
                session.update(_user_id=str(admin_id), _fresh=True)
            parser = Attrs()
            parser.feed(c.get('/manager/contacts').get_data(as_text=True))
            self.assertTrue([t for t in parser.found if 'Quote "Q" Project' in t and t.startswith('Delete project')],
                            parser.found)
            self.assertTrue([t for t in parser.found if t.startswith('Contacts of "Quote "Q" Project"')
                             or t.startswith('All contacts of "Quote "Q" Project"')], parser.found)
        finally:
            with app.app_context():
                db.session.delete(db.session.get(Project, project_id))
                db.session.delete(db.session.get(Employee, admin_id))
                db.session.commit()


class VersionTest(unittest.TestCase):
    """The deployed version is shown to staff (employees, managers, admins) and to nobody else."""

    ROOT = Path(__file__).resolve().parent.parent

    def write(self, folder, **files):
        for name, text in files.items():
            (Path(folder) / name).write_text(text)

    def test_reads_number_and_build_details(self):
        with tempfile.TemporaryDirectory() as folder:
            self.write(folder, VERSION='2.3.4\n', BUILD='abc1234 2026-12-21 14:05\n')
            info = taskify._read_version(folder)
        self.assertEqual(info, {'number': '2.3.4', 'commit': 'abc1234', 'built': '2026-12-21 14:05'})

    def test_build_file_is_optional_and_no_file_means_no_version(self):
        with tempfile.TemporaryDirectory() as folder:
            self.assertIsNone(taskify._read_version(folder))
            self.write(folder, VERSION='1.0.0')
            self.assertEqual(taskify._read_version(folder), {'number': '1.0.0', 'commit': '', 'built': ''})
            self.write(folder, BUILD='\n')                      # an empty build file is no problem either
            self.assertEqual(taskify._read_version(folder)['commit'], '')

    def test_repository_has_a_version_number(self):
        number = (self.ROOT / 'VERSION').read_text().strip()
        self.assertRegex(number, r'^\d+\.\d+\.\d+$')

    def test_only_staff_see_the_version(self):
        number = (self.ROOT / 'VERSION').read_text().strip()
        with app.app_context():
            staff = Employee(username='ver-staff', email='ver-staff@example.invalid')
            admin = Employee(username='ver-admin', email='ver-admin@example.invalid', is_admin=True)
            manager = Employee(username='ver-mgr', email='ver-mgr@example.invalid', is_manager=True)
            contact = Contact(name='Ver Contact', email='ver-contact@example.invalid')
            for person in (staff, admin, manager, contact):
                if isinstance(person, Employee):
                    person.set_password('x' * 12)
            contact.set_password('x' * 12)
            db.session.add_all([staff, admin, manager, contact])
            db.session.commit()
            ids = dict(staff=staff.id, admin=admin.id, manager=manager.id, contact=contact.id)

        def page(who, url='/dashboard', **extra):
            c = app.test_client()
            with c.session_transaction() as session:
                if who in ('staff', 'admin', 'manager'):
                    session.update(_user_id=str(ids[who]), _fresh=True)
                elif who == 'contact':
                    session['contact_id'] = ids['contact']
                session.update(extra)
            return c.get(url, follow_redirects=True).get_data(as_text=True)

        try:
            for who in ('staff', 'manager', 'admin'):
                with self.subTest(who=who):
                    html = page(who)
                    self.assertIn('id="appVersion"', html)
                    self.assertIn(f'Version {number}', html)
            for label, html in [('anonymous', page('anonymous', '/login')),
                                ('contact', page('contact', '/contact/dashboard')),
                                ('contact new ticket', page('contact', '/')),
                                ('admin seen as contact',
                                 page('admin', '/contact/dashboard', view_as_contact_id=ids['contact']))]:
                with self.subTest(who=label):
                    self.assertNotIn('appVersion', html)
                    self.assertNotIn(f'Version {number}', html)
        finally:
            with app.app_context():
                for model, key in ((Employee, 'staff'), (Employee, 'admin'), (Employee, 'manager'),
                                   (Contact, 'contact')):
                    db.session.delete(db.session.get(model, ids[key]))
                db.session.commit()


class LiveUpdateTest(unittest.TestCase):
    """The dashboard asks the server from time to time whether anything changed (a stamp, no ticket data)."""

    @classmethod
    def setUpClass(cls):
        app.config.update(PUBLIC_TICKETS=True, AI_ENABLED=True)
        with app.app_context():
            me = Employee(username='live-me', email='live-me@example.invalid', is_admin=True)
            other = Employee(username='live-other', email='live-other@example.invalid')
            for e in (me, other):
                e.set_password('x' * 12)
            contact = Contact(name='Live Contact', email='live-contact@example.invalid')
            contact.set_password('x' * 12)
            db.session.add_all([me, other, contact])
            db.session.commit()
            cls.ids = dict(me=me.id, other=other.id, contact=contact.id)

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            for model, key in ((Employee, 'me'), (Employee, 'other'), (Contact, 'contact')):
                db.session.delete(db.session.get(model, cls.ids[key]))
            db.session.commit()

    def setUp(self):
        self.made = []

    def tearDown(self):
        with app.app_context():
            for ticket_id in self.made:
                taskify._hard_delete_ticket(ticket_id)

    def _drop_project(self, project_id):
        with app.app_context():
            for ticket_id in list(self.made):
                taskify._hard_delete_ticket(ticket_id)
            self.made.clear()
            db.session.delete(db.session.get(Project, project_id))
            db.session.commit()

    def client(self, who):
        c = app.test_client()
        with c.session_transaction() as session:
            if who in ('me', 'other'):
                session.update(_user_id=str(self.ids[who]), _fresh=True)
            elif who == 'contact':
                session['contact_id'] = self.ids['contact']
        return c

    def stamp(self, view='all', who='me'):
        return self.client(who).get(f'/dashboard/changes?view={view}').get_json()['stamp']

    def add_ticket(self, **fields):
        with app.app_context():
            ticket = Ticket(submitter_email='live@example.invalid', subject='Live', body='<p>x</p>', **fields)
            db.session.add(ticket)
            db.session.commit()
            self.made.append(ticket.id)
            return ticket.id

    def test_stamp_changes_with_new_changed_and_removed_tickets_only(self):
        first = self.stamp()
        self.assertEqual(first, self.stamp())                       # nothing happened
        ticket_id = self.add_ticket()
        second = self.stamp()
        self.assertNotEqual(first, second)                          # a new ticket
        self.assertEqual(second, self.stamp())
        with app.app_context():
            db.session.get(Ticket, ticket_id).status = 'in_progress'
            db.session.commit()
        third = self.stamp()
        self.assertNotEqual(second, third)                          # a changed ticket
        with app.app_context():
            db.session.add(TicketEvent(ticket_id=ticket_id, employee_id=self.ids['other'],
                                       event_type='assignment', to_value='x'))
            db.session.commit()
        fourth = self.stamp()
        self.assertNotEqual(third, fourth)                          # an event (assignment, reply ...)
        with app.app_context():
            taskify._hard_delete_ticket(ticket_id)
        self.made.remove(ticket_id)
        self.assertNotEqual(fourth, self.stamp())                   # a removed ticket

    def test_stamp_follows_the_view(self):
        mine_before = self.stamp('mine')
        self.add_ticket()                                            # not assigned to me
        self.assertEqual(mine_before, self.stamp('mine'))
        with app.app_context():                                      # now it is assigned to me
            ticket_id = self.made[-1]
            db.session.add(Assignment(ticket_id=ticket_id, employee_id=self.ids['me']))
            db.session.commit()
        self.assertNotEqual(mine_before, self.stamp('mine'))

    def test_answer_holds_nothing_but_the_stamp(self):
        self.add_ticket()
        answer = self.client('me').get('/dashboard/changes?view=all')
        self.assertEqual(answer.status_code, 200)
        self.assertEqual(set(answer.get_json()), {'stamp'})
        self.assertNotIn(b'Live', answer.data)                       # no subject, no address

    def test_contacts_and_visitors_get_nothing(self):
        self.add_ticket()
        for who in ('contact', 'anonymous'):
            with self.subTest(who=who):
                answer = self.client(who).get('/dashboard/changes?view=all')
                self.assertIn(answer.status_code, (301, 302, 303, 401, 403))
                self.assertNotIn(b'stamp', answer.data)

    def test_dashboard_hands_over_what_the_script_needs(self):
        data = SeparationTest.json_blocks(SeparationTest(),self.client('me').get('/dashboard?view=all').get_data(as_text=True))['pageData']
        live = data['live']
        self.assertEqual(set(live), {'url', 'view', 'stamp', 'interval', 'texts'})
        self.assertEqual(live['view'], 'all')
        self.assertEqual(live['stamp'], self.stamp('all'))
        self.assertGreaterEqual(live['interval'], 15)
        self.assertEqual(set(live['texts']), {'updated', 'offline', 'paused', 'changes', 'refresh', 'seconds', 'minutes'})

    def test_dashboard_marks_the_parts_the_script_may_replace(self):
        with app.app_context():
            project = Project(name='Live Project')
            db.session.add(project)
            db.session.commit()
            project_id = project.id
        self.add_ticket(project_id=project_id)
        html = self.client('me').get('/dashboard?view=all').get_data(as_text=True)
        for region in ('stats', 'projects', 'tickets', 'feed'):
            with self.subTest(region=region):
                self.assertEqual(html.count(f'data-live-region="{region}"'), 1)
        with app.app_context():
            self.addCleanup(lambda: self._drop_project(project_id))
        # what is typed or opened must survive a replacement: the filter form is not among the parts
        form_at = html.index('id="dashForm"')
        for region in ('tickets', 'feed', 'stats'):
            marker = html.index(f'data-live-region="{region}"')
            self.assertFalse(marker < form_at < html.index('</form>', form_at) < marker,
                             f'{region} must not contain the filter form')

    def test_interval_is_one_minute(self):
        data = SeparationTest.json_blocks(SeparationTest(), self.client('me').get('/dashboard').get_data(as_text=True))
        self.assertEqual(data['pageData']['live']['interval'], 60)

    def test_background_fetch_leaves_flash_messages_alone(self):
        c = self.client('me')
        with c.session_transaction() as session:
            session['_flashes'] = [('info', 'Unread message from another tab')]
        quiet = c.get('/dashboard', headers={'X-Live-Update': '1'}).get_data(as_text=True)
        self.assertNotIn('Unread message from another tab', quiet)
        with c.session_transaction() as session:
            self.assertTrue(session.get('_flashes'))                  # still waiting for its page
        shown = c.get('/dashboard').get_data(as_text=True)
        self.assertIn('Unread message from another tab', shown)


class TicketNumberTest(unittest.TestCase):
    """Sentinel tickets of the self-tests must not use up ticket numbers."""

    @classmethod
    def setUpClass(cls):
        app.config.update(AI_ENABLED=False)
        with app.app_context():
            admin = Employee(username='number-admin', email='number-admin@example.invalid', is_admin=True)
            admin.set_password('x' * 12)
            db.session.add(admin)
            db.session.commit()
            cls.admin_id = admin.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.delete(db.session.get(Employee, cls.admin_id))
            db.session.commit()

    def new_ticket(self):
        with app.app_context():
            ticket = Ticket(submitter_email='number@example.invalid', subject='Number', body='<p>x</p>')
            db.session.add(ticket)
            db.session.commit()
            return ticket.id

    def drop(self, *ticket_ids):
        with app.app_context():
            for ticket_id in ticket_ids:
                taskify._hard_delete_ticket(ticket_id)

    def test_numbers_of_deleted_tickets_return_after_restore(self):
        first = self.new_ticket()
        with app.app_context():
            before = taskify._ticket_counter()
        spent = [self.new_ticket() for _ in range(3)]
        self.drop(*spent)
        with app.app_context():
            taskify._restore_ticket_counter(before)
        second = self.new_ticket()
        self.drop(first, second)
        self.assertEqual(second, first + 1)

    def test_restore_never_goes_below_a_ticket_that_exists(self):
        first = self.new_ticket()
        with app.app_context():
            before = taskify._ticket_counter()
        kept = self.new_ticket()
        with app.app_context():
            taskify._restore_ticket_counter(before)
        after = self.new_ticket()
        self.drop(first, kept, after)
        self.assertEqual(after, kept + 1)

    def test_self_tests_leave_the_next_number_alone(self):
        first = self.new_ticket()
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.admin_id), _fresh=True)
        self.assertEqual(client.post('/admin/tests').status_code, 200)
        second = self.new_ticket()
        self.drop(first, second)
        self.assertEqual(second, first + 1)


class LiveBarTest(unittest.TestCase):
    """The dashboard shows how long ago it was checked as a short bar that fills up."""

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='bar-staff', email='bar-staff@example.invalid')
            staff.set_password('x' * 12)
            db.session.add(staff)
            db.session.commit()
            cls.staff_id = staff.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.commit()

    def page(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        return client.get('/dashboard').get_data(as_text=True)

    def test_status_holds_a_bar_with_its_fill(self):
        html = self.page()
        status = html[html.index('id="liveStatus"'):]
        status = status[:status.index('</span>\n        </form>')]
        self.assertIn('id="liveFill"', status)
        self.assertRegex(status, r'class="live-track[^"]*"[^>]*>\s*<span id="liveFill" class="live-fill')

    def test_bar_is_styled_and_driven_by_the_script(self):
        root = Path(__file__).resolve().parent.parent / 'static'
        self.assertIn('.live-fill', (root / 'style.css').read_text())
        script = (root / 'dashboard.js').read_text()
        self.assertIn("getElementById('liveFill')", script)
        self.assertIn('style.width', script)


class ReplyPendingTest(unittest.TestCase):
    """A ticket waits for an answer while the contact wrote last and it is still being worked on."""

    @classmethod
    def setUpClass(cls):
        app.config.update(AI_ENABLED=False)
        with app.app_context():
            staff = Employee(username='reply-staff', email='reply-staff@example.invalid')
            staff.set_password('x' * 12)
            contact = Contact(name='Reply Contact', email='reply-contact@example.invalid')
            contact.set_password('x' * 12)
            db.session.add_all([staff, contact])
            db.session.commit()
            cls.staff_id, cls.contact_id = staff.id, contact.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.delete(db.session.get(Contact, cls.contact_id))
            db.session.commit()

    def setUp(self):
        self.made = []
        self.clock = datetime(2026, 12, 1, 9, 0)

    def tearDown(self):
        with app.app_context():
            for ticket_id in self.made:
                taskify._hard_delete_ticket(ticket_id)

    def tick(self):
        self.clock += timedelta(minutes=5)
        return self.clock

    def ticket(self, status='open', last='contact'):
        """A ticket with one message of the contact, or of staff when ``last`` is 'staff'."""
        with app.app_context():
            ticket = Ticket(submitter_email='reply-contact@example.invalid', subject='Reply', body='<p>x</p>',
                            status=status, created_at=self.tick(), updated_at=self.tick())
            db.session.add(ticket)
            db.session.commit()
            self.made.append(ticket.id)
            if last == 'contact':
                self.message(ticket.id, contact=True)
            elif last == 'staff':
                self.message(ticket.id, contact=False)
            return ticket.id

    def message(self, ticket_id, contact=True):
        with app.app_context():
            msg = Message(ticket_id=ticket_id, employee_id=None if contact else self.staff_id, body='<p>m</p>',
                          is_contact_visible=not contact, is_contact_reply=contact, created_at=self.tick())
            db.session.add(msg)
            db.session.commit()
            return msg.id

    def staff(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        return client

    def dashboard(self, query=''):
        """The key figure, the tickets with the marker and the ones the filter lists."""
        seen = {}

        def rendered(sender, template, context, **extra):
            if template.name == 'dashboard.html':
                seen.update(stats=context['stats'], marked=set(context['awaiting_reply_ids']),
                            listed={t.id for t in context['tickets']})
        with template_rendered.connected_to(rendered, app):
            self.assertEqual(self.staff().get('/dashboard?view=all&status=all' + query).status_code, 200)
        return seen

    def state(self, ticket_id):
        with app.app_context():
            ticket = db.session.get(Ticket, ticket_id)
            return ticket.status, [e.event_type for e in ticket.events.order_by(TicketEvent.id)]

    def dismiss(self, ticket_id, client=None):
        return (client or self.staff()).post(f'/tickets/{ticket_id}/no-reply-needed')

    def mail_reply(self, ticket_id):
        with app.app_context():
            ticket = db.session.get(Ticket, ticket_id)
            taskify.inbound._add_inbound_reply(ticket, '<p>again</p>', received=self.tick(),
                                               sender='reply-contact@example.invalid')
            db.session.commit()

    def resolve(self, ticket_id):
        response = self.staff().post(f'/tickets/{ticket_id}/status', data={'status': 'resolved', 'notify_submitter': '0'})
        self.assertIn(response.status_code, (200, 302))

    def test_open_ticket_with_a_reply_waits(self):
        waiting = self.ticket('open')
        seen = self.dashboard('&awaiting=1')
        self.assertIn(waiting, seen['marked'])
        self.assertIn(waiting, seen['listed'])
        self.assertGreaterEqual(seen['stats']['awaiting'], 1)

    def test_staff_answer_ends_the_wait(self):
        answered = self.ticket('open', last='staff')
        self.assertNotIn(answered, self.dashboard()['marked'])

    def test_resolved_ticket_does_not_wait(self):
        waiting = self.ticket('open')
        before = self.dashboard()['stats']['awaiting']
        self.resolve(waiting)
        seen = self.dashboard()
        self.assertNotIn(waiting, seen['marked'])
        self.assertNotIn(waiting, self.dashboard('&awaiting=1')['listed'])
        self.assertEqual(seen['stats']['awaiting'], before - 1)

    def test_resolved_ticket_with_a_last_reply_is_not_marked_in_the_list(self):
        done = self.ticket('resolved')           # the state of old data: resolved after the reply
        closed = self.ticket('closed')
        seen = self.dashboard()
        self.assertNotIn(done, seen['marked'])
        self.assertNotIn(closed, seen['marked'])

    def test_new_message_reopens_and_marks(self):
        done = self.ticket('resolved', last='staff')
        self.mail_reply(done)
        self.assertEqual(self.state(done)[0], 'open')
        seen = self.dashboard('&awaiting=1')
        self.assertIn(done, seen['marked'])
        self.assertIn(done, seen['listed'])

    def test_no_reply_needed_removes_the_marker_only(self):
        waiting = self.ticket('open')
        before = self.dashboard()['stats']['awaiting']
        self.assertEqual(self.dismiss(waiting).status_code, 302)
        status, events = self.state(waiting)
        self.assertEqual(status, 'open')
        self.assertIn('no_reply_needed', events)
        seen = self.dashboard()
        self.assertNotIn(waiting, seen['marked'])
        self.assertNotIn(waiting, self.dashboard('&awaiting=1')['listed'])
        self.assertEqual(seen['stats']['awaiting'], before - 1)

    def test_no_reply_needed_resolves_a_ticket_the_message_reopened(self):
        done = self.ticket('resolved', last='staff')
        self.mail_reply(done)
        self.dismiss(done)
        status, events = self.state(done)
        self.assertEqual(status, 'resolved')
        self.assertEqual(events[-2:], ['no_reply_needed', 'status'])
        self.assertNotIn(done, self.dashboard()['marked'])

    def test_no_reply_needed_leaves_a_ticket_staff_reopened(self):
        done = self.ticket('resolved', last='staff')
        self.mail_reply(done)
        self.staff().post(f'/tickets/{done}/status', data={'status': 'in_progress', 'notify_submitter': '0'})
        self.staff().post(f'/tickets/{done}/status', data={'status': 'open', 'notify_submitter': '0'})
        self.dismiss(done)
        self.assertEqual(self.state(done)[0], 'open')

    def test_the_next_message_marks_the_ticket_again(self):
        waiting = self.ticket('open')
        self.dismiss(waiting)
        self.message(waiting, contact=True)
        self.assertIn(waiting, self.dashboard()['marked'])

    def test_nothing_to_dismiss_changes_nothing(self):
        answered = self.ticket('open', last='staff')
        resolved = self.ticket('resolved')
        for ticket_id in (answered, resolved):
            before = self.state(ticket_id)
            self.dismiss(ticket_id)
            self.assertEqual(self.state(ticket_id), before)

    def test_only_staff_may_dismiss(self):
        waiting = self.ticket('open')
        anonymous = app.test_client()
        contact = app.test_client()
        with contact.session_transaction() as session:
            session['contact_id'] = self.contact_id
        for client in (anonymous, contact):
            self.assertIn(self.dismiss(waiting, client).status_code, (302, 401, 403))
        self.assertNotIn('no_reply_needed', self.state(waiting)[1])
        self.assertIn(waiting, self.dashboard()['marked'])

    def test_ticket_page_offers_the_action_only_while_waiting(self):
        waiting = self.ticket('open')
        answered = self.ticket('open', last='staff')
        url = '/tickets/%d/no-reply-needed'
        self.assertIn(url % waiting, self.staff().get(f'/tickets/{waiting}').get_data(as_text=True))
        self.assertNotIn(url % answered, self.staff().get(f'/tickets/{answered}').get_data(as_text=True))


class StatTilesTest(unittest.TestCase):
    """The key figures: fixed order, colour only for "Reply pending" and "Unassigned", a second click lifts the filter."""

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='tiles-staff', email='tiles-staff@example.invalid')
            staff.set_password('x' * 12)
            db.session.add(staff)
            db.session.commit()
            cls.staff_id = staff.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.commit()

    def page(self, query=''):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        html = client.get('/dashboard?view=all' + query).get_data(as_text=True)
        strip = html[html.index('data-live-region="stats"'):html.index('class="dash-grid')]
        # (tone, link) of each tile, in the order of the page
        return re.findall(r'<a href="([^"]*)"[^>]*>\s*<div data-tone="([a-z]+)"', strip)

    def test_order_and_tones(self):
        tiles = self.page()
        self.assertEqual([tone for _href, tone in tiles], ['reply', 'neutral', 'danger', 'neutral', 'neutral'])

    def test_order_by_link(self):
        hrefs = [href for href, _tone in self.page()]
        for href, wanted in zip(hrefs, ('awaiting=1', 'status=open', 'unassigned=1', 'status=in_progress', 'resolved_week=1')):
            self.assertIn(wanted, href)

    def test_second_click_lifts_the_filter(self):
        for query, name in (('&awaiting=1', 'awaiting'), ('&status=open', 'status=open'),
                            ('&unassigned=1', 'unassigned'), ('&status=in_progress', 'status=in_progress'),
                            ('&resolved_week=1', 'resolved_week')):
            with self.subTest(filter=name):
                tiles = self.page(query)
                self.assertEqual(sum(name in href.replace('&amp;', '&') for href, _t in tiles), 0, name)

    def test_neutral_tone_is_styled(self):
        css = (Path(__file__).resolve().parent.parent / 'static' / 'style.css').read_text()
        self.assertRegex(css, r'\.stat-card\[data-tone="neutral"\]\s*\{')


class DashboardHeatmapLinkTest(unittest.TestCase):
    """"Show activity heatmap" above the dashboard is plain text; "New ticket" stays the one filled button."""

    root = Path(__file__).resolve().parent.parent
    css = (root / 'static' / 'style.css').read_text()
    page = (root / 'templates' / 'dashboard.html').read_text()

    def rule(self, selector):
        found = re.findall(r'^' + re.escape(selector) + r'\s*\{([^}]*)\}', self.css, re.M)
        self.assertTrue(found, selector)
        return found[-1]

    def test_new_ticket_is_the_only_filled_button(self):
        actions = self.page[self.page.index('page-actions'):self.page.index('</div>\n</div>', self.page.index('page-actions'))]
        self.assertEqual(actions.count('btn-primary'), 1)
        self.assertIn('url_for(\'submit\')', actions)

    def test_heatmap_button_is_plain_text(self):
        rule = self.rule('.page-actions .heatmap-toggle')
        self.assertIn('background: transparent', rule)
        self.assertRegex(rule, r'border:\s*(0|none)')

    def test_ai_button_keeps_its_look(self):
        # the AI buttons are one family: the dashboard does not restyle its own
        self.assertNotIn('.page-actions .btn.btn-ai', self.css)


class DashboardRowsTest(unittest.TestCase):
    """A ticket of the staff list: the subject, below it small number, project, submitter, comments and eye;
    status, assignee and age on the right."""

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='rows-staff', email='rows-staff@example.invalid')
            staff.set_password('x' * 12)
            project = Project(name='Rows Project')
            db.session.add_all([staff, project])
            db.session.commit()
            ticket = Ticket(submitter_email='rows@example.invalid', subject='Rowtest subject', body='<p>x</p>',
                            project_id=project.id)
            db.session.add(ticket)
            db.session.commit()
            for n in range(3):
                db.session.add(Message(ticket_id=ticket.id, employee_id=None, body='<p>m</p>',
                                       is_contact_reply=True, created_at=datetime(2026, 12, 1, 9, n)))
            db.session.add(TicketWatch(ticket_id=ticket.id, employee_id=staff.id))
            db.session.commit()
            cls.staff_id, cls.project_id, cls.ticket_id = staff.id, project.id, ticket.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            taskify._hard_delete_ticket(cls.ticket_id)
            db.session.delete(db.session.get(Project, cls.project_id))
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.commit()

    def html(self, query=''):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        return client.get('/dashboard?view=all&status=all' + query).get_data(as_text=True)

    def row(self, query=''):
        html = self.html(query)
        at = html.index('Rowtest subject')
        return html[html.rindex('<tr', 0, at):html.index('</tr>', at)]

    def test_columns_are_subject_status_assignee_age(self):
        html = self.html()
        head = html[html.index('<thead'):html.index('</thead>')]
        titles = [re.sub(r'<[^>]+>|\s+', ' ', t).strip() for t in re.findall(r'<th[^>]*>(.*?)</th>', head, re.S)]
        self.assertEqual(titles, ['Subject', 'Status', 'Assignee', 'Age'])

    def test_row_has_no_columns_for_number_project_or_submitter(self):
        row = self.row()
        for name in ('col-id', 'col-project', 'col-submitter'):
            self.assertNotIn(name, row)

    def test_meta_line_holds_number_project_submitter_comments_and_eye(self):
        row = self.row()
        meta = row[row.index('subject-meta'):]
        meta = meta[:meta.index('</td>')]
        self.assertIn(f'#{self.ticket_id}', meta)
        self.assertLess(meta.index(f'#{self.ticket_id}'), meta.index('Rows Project'))
        self.assertLess(meta.index('Rows Project'), meta.index('rows@example.invalid'))
        self.assertLess(meta.index('rows@example.invalid'), meta.index('thread-size'))
        self.assertLess(meta.index('thread-size'), meta.index('bi-eye'))

    def test_subject_line_keeps_only_the_marks(self):
        row = self.row()
        flags = row[row.index('subject-flags'):row.index('</td>')]   # the marks are the last part of the cell
        self.assertNotIn('thread-size', flags)
        self.assertNotIn('bi-eye', flags)

    def test_project_is_left_out_while_one_project_is_chosen(self):
        row = self.row('&project=Rows Project')
        meta = row[row.index('subject-meta'):]
        self.assertNotIn('Rows Project', meta[:meta.index('</td>')])


class MetaLineTest(unittest.TestCase):
    """The small line below a subject stays one line however long project or submitter are: they are cut and
    their full text is in the tooltip."""

    root = Path(__file__).resolve().parent.parent
    css = (root / 'static' / 'style.css').read_text()

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='meta-staff', email='meta-staff@example.invalid')
            staff.set_password('x' * 12)
            project = Project(name='Meta Project With A Rather Long Name')
            db.session.add_all([staff, project])
            db.session.commit()
            ticket = Ticket(submitter_email='meta@example.invalid', subject='Metatest subject', body='<p>x</p>',
                            project_id=project.id)
            db.session.add(ticket)
            db.session.commit()
            cls.staff_id, cls.project_id, cls.ticket_id = staff.id, project.id, ticket.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            taskify._hard_delete_ticket(cls.ticket_id)
            db.session.delete(db.session.get(Project, cls.project_id))
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.commit()

    def rule(self, selector):
        found = re.findall(r'^' + re.escape(selector) + r'\s*\{([^}]*)\}', self.css, re.M)
        self.assertTrue(found, selector)
        return found[-1]

    def test_line_does_not_wrap(self):
        self.assertIn('flex-wrap: nowrap', self.rule('.ticket-table-staff .subject-meta'))

    def test_long_parts_are_cut_with_dots(self):
        rule = self.rule('.ticket-table-staff :is(.subject-project, .subject-from)')
        for declaration in ('text-overflow: ellipsis', 'white-space: nowrap', 'min-width: 0', 'overflow: hidden'):
            self.assertIn(declaration, rule)

    def test_number_comments_and_eye_keep_their_place(self):
        self.assertIn('flex-shrink: 0', self.rule('.ticket-table-staff :is(.subject-id, .thread-size, .bi-eye)'))

    def test_project_tooltip_is_its_full_name(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        html = client.get('/dashboard?view=all&status=all').get_data(as_text=True)
        meta = html[html.index('Metatest subject'):]
        meta = meta[meta.index('subject-meta'):meta.index('</td>')]
        self.assertRegex(meta, r'class="subject-project[^"]*"\s+title="Meta Project With A Rather Long Name"')


class ContactRowsTest(unittest.TestCase):
    """The contact list follows the staff list: subject first, below it small the number, project and replies;
    status and age on the right. Contacts still see only their own tickets."""

    root = Path(__file__).resolve().parent.parent
    css = (root / 'static' / 'style.css').read_text()

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            mine = Contact(name='Rows Mine', email='rows-mine@example.invalid')
            other = Contact(name='Rows Other', email='rows-other@example.invalid')
            mine.set_password('x' * 12)
            other.set_password('x' * 12)
            project = Project(name='Rows Project')
            db.session.add_all([mine, other, project])
            db.session.commit()
            cls.ids = []
            for subject, email in (('Rows own ticket', mine.email), ('Rows foreign ticket', other.email)):
                ticket = Ticket(submitter_email=email, subject=subject, body='<p>x</p>', project_id=project.id)
                db.session.add(ticket)
                db.session.commit()
                cls.ids.append(ticket.id)
            cls.mine_id, cls.other_id, cls.project_id = mine.id, other.id, project.id
            cls.own_ticket_id = cls.ids[0]

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            for ticket_id in cls.ids:
                taskify._hard_delete_ticket(ticket_id)
            db.session.delete(db.session.get(Project, cls.project_id))
            db.session.delete(db.session.get(Contact, cls.mine_id))
            db.session.delete(db.session.get(Contact, cls.other_id))
            db.session.commit()

    def page(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(contact_id=self.mine_id)
        return client.get('/contact/dashboard?status=all').get_data(as_text=True)

    def row(self):
        html = self.page()
        at = html.index('Rows own ticket')
        return html[html.rindex('<tr', 0, at):html.index('</tr>', at)]

    def test_columns_are_subject_status_age(self):
        head = self.page()
        head = head[head.index('<thead'):head.index('</thead>')]
        self.assertEqual(re.findall(r'<th[^>]*>\s*([^<\s][^<]*?)\s*</th>', head), ['Subject', 'Status', 'Age'])

    def test_small_line_has_number_and_project(self):
        row = self.row()
        meta = row[row.index('subject-meta'):]
        self.assertIn(f'#{self.own_ticket_id}', meta)
        self.assertIn('Rows Project', meta)
        self.assertLess(meta.index(f'#{self.own_ticket_id}'), meta.index('Rows Project'))

    def test_cells_carry_the_column_classes_for_phones(self):
        row = self.row()
        for name in ('col-subject', 'col-status', 'col-age'):
            self.assertIn(name, row)

    def test_contact_table_has_its_own_phone_layout(self):
        self.assertRegex(self.css, r'\.ticket-table-contact tr\s*\{[^}]*grid-template-areas')

    def test_small_line_stays_one_line(self):
        found = re.findall(r'^\.ticket-table-contact \.subject-meta\s*\{([^}]*)\}', self.css, re.M)
        self.assertTrue(found)
        self.assertIn('flex-wrap: nowrap', found[-1])

    def test_other_contacts_ticket_stays_hidden(self):
        html = self.page()
        self.assertNotIn('Rows foreign ticket', html)
        self.assertNotIn('rows-other@example.invalid', html)


class FlashGroupingTest(unittest.TestCase):
    """Messages of one request come in one box per kind: errors first, then warnings, success, info.
    Equal messages appear once; several messages of a kind are a list."""

    def page(self, flashes):
        client = app.test_client()
        with client.session_transaction() as session:
            session['_flashes'] = flashes
        return client.get('/login').get_data(as_text=True)

    def boxes(self, html):
        return re.findall(r'<div class="alert alert-(\w+)[^"]*"[^>]*>(.*?)</div>', html, re.S)

    def test_one_box_per_kind_in_fixed_order(self):
        html = self.page([('info', 'Info A'), ('success', 'Success A'), ('danger', 'Danger A'),
                          ('info', 'Info B'), ('warning', 'Warning A'), ('success', 'Success B')])
        self.assertEqual([kind for kind, _ in self.boxes(html)], ['danger', 'warning', 'success', 'info'])

    def test_several_messages_are_a_list(self):
        html = self.page([('info', 'Mail to a'), ('info', 'Mail to b')])
        (kind, body), = self.boxes(html)
        self.assertEqual(re.findall(r'<li>\s*(.*?)\s*</li>', body, re.S), ['Mail to a', 'Mail to b'])

    def test_one_message_stays_plain_text(self):
        html = self.page([('success', 'Only one')])
        (kind, body), = self.boxes(html)
        self.assertIn('Only one', body)
        self.assertNotIn('<li', body)

    def test_equal_messages_appear_once(self):
        html = self.page([('info', 'Same'), ('info', 'Same')])
        (kind, body), = self.boxes(html)
        self.assertEqual(body.count('Same'), 1)
        self.assertNotIn('<li', body)

    def test_each_box_can_be_closed(self):
        html = self.page([('info', 'A'), ('success', 'B')])
        self.assertEqual(html.count('data-bs-dismiss="alert"'), 2)


class ContactFlagsAlignTest(unittest.TestCase):
    """The "Reply from support" label of the contact list sits in the middle of the row, level with the status."""

    css = (Path(__file__).resolve().parent.parent / 'static' / 'style.css').read_text()

    def test_row_is_a_centred_flex_box(self):
        found = re.findall(r'^\.ticket-table-contact \.subject-row\s*\{([^}]*)\}', self.css, re.M)
        self.assertTrue(found)
        self.assertIn('align-items: center', found[-1])
        self.assertIn('display: flex', found[-1])

    def test_flags_are_beside_subject_and_meta_not_in_the_first_line(self):
        template = (Path(__file__).resolve().parent.parent / 'templates' / 'contact' / 'dashboard.html').read_text()
        row = template[template.index('class="subject-row"'):template.index('col-status')]
        self.assertLess(row.index('subject-main'), row.index('subject-flags'))
        main = row[row.index('subject-main'):row.index('subject-flags')]
        self.assertIn('subject-line', main)
        self.assertIn('subject-meta', main)


class ContactLabelOnResolvedTest(unittest.TestCase):
    """"Reply from support" asks the contact to act: it shows on active tickets only, like the key figure."""

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='lab-staff', email='lab-staff@example.invalid')
            staff.set_password('x' * 12)
            contact = Contact(name='Lab Contact', email='lab-contact@example.invalid')
            contact.set_password('x' * 12)
            db.session.add_all([staff, contact])
            db.session.commit()
            cls.ids = []
            for subject, status in (('Lab active', 'open'), ('Lab resolved', 'resolved'), ('Lab closed', 'closed')):
                ticket = Ticket(submitter_email=contact.email, subject=subject, body='<p>x</p>', status=status)
                db.session.add(ticket)
                db.session.commit()
                db.session.add(Message(ticket_id=ticket.id, employee_id=staff.id, body='<p>answer</p>',
                                       is_contact_visible=True, is_contact_reply=False,
                                       created_at=datetime(2026, 12, 1, 9, 0)))
                cls.ids.append(ticket.id)
            db.session.commit()
            cls.staff_id, cls.contact_id = staff.id, contact.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            for ticket_id in cls.ids:
                taskify._hard_delete_ticket(ticket_id)
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.delete(db.session.get(Contact, cls.contact_id))
            db.session.commit()

    def row(self, subject):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(contact_id=self.contact_id)
        html = client.get('/contact/dashboard?status=all').get_data(as_text=True)
        at = html.index(subject)
        return html[html.rindex('<tr', 0, at):html.index('</tr>', at)]

    def test_active_ticket_has_the_label(self):
        self.assertIn('Reply from support', self.row('Lab active'))

    def test_resolved_ticket_has_no_label(self):
        self.assertNotIn('Reply from support', self.row('Lab resolved'))

    def test_closed_ticket_has_no_label(self):
        self.assertNotIn('Reply from support', self.row('Lab closed'))


class PrivacyLinkTest(unittest.TestCase):
    """PRIVACY_URL puts a link to the privacy policy in the footer and under the submit form. Empty: no link.
    Only http(s) addresses are used."""

    URL = 'https://example.invalid/datenschutz'

    def get(self, path, url):
        previous = app.config.get('PRIVACY_URL', ''), app.config.get('PUBLIC_TICKETS')
        app.config.update(PRIVACY_URL=url, PUBLIC_TICKETS=True)
        try:
            return app.test_client().get(path).get_data(as_text=True)
        finally:
            app.config.update(PRIVACY_URL=previous[0], PUBLIC_TICKETS=previous[1])

    def test_no_setting_no_link(self):
        for path in ('/login', '/'):
            self.assertNotIn('privacy-link', self.get(path, ''))

    def test_footer_has_the_link(self):
        html = self.get('/login', self.URL)
        footer = html[html.index('<footer'):]
        self.assertRegex(footer, r'<a [^>]*class="privacy-link[^"]*"[^>]*href="' + re.escape(self.URL) + '"')
        self.assertIn('Privacy policy', footer)

    def test_form_has_the_link_after_the_button(self):
        html = self.get('/', self.URL)
        form = html[html.index('<form'):html.index('</form>')]
        self.assertIn(self.URL, form)
        self.assertLess(form.index('type="submit"'), form.index('privacy-link'))

    def test_link_opens_safely(self):
        html = self.get('/login', self.URL)
        tag = re.search(r'<a [^>]*privacy-link[^>]*>', html).group(0)
        self.assertIn('rel="noopener noreferrer"', tag)
        self.assertIn('target="_blank"', tag)

    def test_unsafe_addresses_are_ignored(self):
        for bad in ('javascript:alert(1)', 'data:text/html,x', '//evil.invalid/x', 'ftp://example.invalid/x', 'datenschutz'):
            self.assertNotIn('privacy-link', self.get('/login', bad), bad)

    def test_setting_is_read_from_the_environment(self):
        text = (Path(__file__).resolve().parent.parent / 'config.py').read_text()
        self.assertIn("PRIVACY_URL = os.environ.get('PRIVACY_URL'", text)


class CardCornersTest(unittest.TestCase):
    """The outer corners of cards are less round; pills and the other elements keep theirs."""

    css = (Path(__file__).resolve().parent.parent / 'static' / 'style.css').read_text()

    def test_card_radius_is_small(self):
        self.assertRegex(self.css, r'--bs-card-border-radius:\s*\.3rem;')
        self.assertRegex(self.css, r'--bs-card-inner-border-radius:\s*calc\(\.3rem - 1px\);')

    def test_other_radii_are_unchanged(self):
        self.assertIn('--bs-border-radius:    .375rem;', self.css)
        self.assertIn('--bs-border-radius-lg: .5rem;', self.css)
        self.assertGreaterEqual(self.css.count('border-radius: 50rem;'), 5)


class StaffFlagsAlignTest(unittest.TestCase):
    """In the staff list the marks (lock, stars, reply arrow, GitHub, paperclip) sit in the middle of the row,
    level with the status, beside the subject and its small line."""

    root = Path(__file__).resolve().parent.parent
    css = (root / 'static' / 'style.css').read_text()

    def test_row_is_a_centred_flex_box(self):
        found = re.findall(r'^\.ticket-table-staff \.subject-row\s*\{([^}]*)\}', self.css, re.M)
        self.assertTrue(found)
        self.assertIn('display: flex', found[-1])
        self.assertIn('align-items: center', found[-1])

    def test_marks_follow_subject_and_small_line(self):
        template = (self.root / 'templates' / 'dashboard.html').read_text()
        row = template[template.index('class="subject-row"'):template.index('col-status')]
        self.assertLess(row.index('subject-main'), row.index('subject-flags'))
        main = row[row.index('subject-main'):row.index('subject-flags')]
        self.assertIn('subject-line', main)
        self.assertIn('subject-meta', main)

    def test_reply_arrow_is_among_the_marks(self):
        template = (self.root / 'templates' / 'dashboard.html').read_text()
        row = template[template.index('class="subject-row"'):template.index('col-status')]
        self.assertGreater(row.index('reply-pending'), row.index('subject-flags'))


class ContactDeleteTest(unittest.TestCase):
    """Deleting a contact anonymises their address and name in tickets and messages, or deletes their tickets.
    Other contacts are not touched."""

    def setUp(self):
        with app.app_context():
            suffix = uuid.uuid4().hex[:8]
            self.suffix = suffix
            manager = Employee(username=f'del-mgr-{suffix}', email=f'del-mgr-{suffix}@example.invalid', is_manager=True)
            manager.set_password('x' * 12)
            gone = Contact(name=f'Gone Person {suffix}', email=f'gone-{suffix}@example.invalid')
            gone.set_password('x' * 12)
            gone.other_emails = [ContactEmail(email=f'gone-private-{suffix}@example.invalid')]
            stay = Contact(name=f'Stay Person {suffix}', email=f'gone-{suffix}x@example.invalid')   # a similar address
            stay.set_password('x' * 12)
            db.session.add_all([manager, gone, stay])
            db.session.commit()
            self.manager_id, self.gone_id, self.stay_id = manager.id, gone.id, stay.id
            self.main, self.private, self.stay_mail = gone.email, f'gone-private-{suffix}@example.invalid', stay.email
            self.tickets = {}
            for key, email in (('main', self.main), ('private', self.private), ('stay', self.stay_mail)):
                ticket = Ticket(submitter_email=email, subject=f'Ticket {key} {suffix}', body='<p>text</p>')
                db.session.add(ticket)
                db.session.commit()
                self.tickets[key] = ticket.id
            for key, email, name in (('main', self.main, f'Gone Person {suffix}'),
                                     ('stay', self.stay_mail, f'Stay Person {suffix}')):
                db.session.add(Message(ticket_id=self.tickets[key], body='<p>reply</p>', is_contact_reply=True,
                                       sender_email=email, author_name=name))
            db.session.commit()

    def tearDown(self):
        with app.app_context():
            for ticket_id in self.tickets.values():
                if db.session.get(Ticket, ticket_id):
                    taskify._hard_delete_ticket(ticket_id)
            for model, ident in ((Employee, self.manager_id), (Contact, self.gone_id), (Contact, self.stay_id)):
                obj = db.session.get(model, ident)
                if obj:
                    db.session.delete(obj)
            db.session.commit()

    def client(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.manager_id), _fresh=True)
        return client

    def delete(self, **form):
        return self.client().post(f'/manager/contacts/{self.gone_id}/delete', data=form)

    def occurrences(self, text):
        """Every text column of every table that holds the text."""
        found = []
        with app.app_context():
            for table in db.metadata.tables.values():
                for column in table.columns:
                    if isinstance(column.type, (db.String, db.Text)) or column.type.__class__.__name__ == 'LongText':
                        count = db.session.execute(
                            db.select(db.func.count()).select_from(table).where(db.func.lower(column).like(f'%{text.lower()}%'))
                        ).scalar()
                        if count:
                            found.append(f'{table.name}.{column.name}')
        return found

    def test_default_keeps_tickets_and_removes_the_person(self):
        self.assertEqual(self.delete().status_code, 302)
        for needle in (self.main, self.private, f'Gone Person {self.suffix}'):
            self.assertEqual(self.occurrences(needle), [], needle)
        with app.app_context():
            self.assertIsNone(db.session.get(Contact, self.gone_id))
            for key in ('main', 'private'):
                ticket = db.session.get(Ticket, self.tickets[key])
                self.assertIsNotNone(ticket)
                self.assertEqual(ticket.submitter_email, f'deleted-{self.gone_id}@invalid')
                self.assertEqual(ticket.body, '<p>text</p>')
            message = Message.query.filter_by(ticket_id=self.tickets['main']).one()
            self.assertEqual(message.sender_email, f'deleted-{self.gone_id}@invalid')
            self.assertEqual(message.author_name, 'Deleted contact')

    def test_other_contacts_are_not_touched(self):
        self.delete()
        with app.app_context():
            self.assertEqual(db.session.get(Ticket, self.tickets['stay']).submitter_email, self.stay_mail)
            message = Message.query.filter_by(ticket_id=self.tickets['stay']).one()
            self.assertEqual((message.sender_email, message.author_name), (self.stay_mail, f'Stay Person {self.suffix}'))
            self.assertIsNotNone(db.session.get(Contact, self.stay_id))

    def test_option_deletes_their_tickets(self):
        self.delete(delete_tickets='1')
        with app.app_context():
            self.assertIsNone(db.session.get(Ticket, self.tickets['main']))
            self.assertIsNone(db.session.get(Ticket, self.tickets['private']))
            self.assertIsNotNone(db.session.get(Ticket, self.tickets['stay']))
            self.assertEqual(Message.query.filter_by(ticket_id=self.tickets['main']).count(), 0)
        self.assertEqual(self.occurrences(self.main), [])

    def test_anonymised_address_does_not_lead_to_a_new_contact(self):
        self.delete()
        with app.app_context():
            again = Contact(name='Again', email=self.main)
            again.set_password('x' * 12)
            db.session.add(again)
            db.session.commit()
            try:
                self.assertFalse(again.owns(db.session.get(Ticket, self.tickets['main']).submitter_email))
            finally:
                db.session.delete(again)
                db.session.commit()

    def test_bulk_delete_anonymises_too(self):
        with app.app_context():
            admin = Employee(username=f'del-adm-{self.suffix}', email=f'del-adm-{self.suffix}@example.invalid', is_admin=True)
            admin.set_password('x' * 12)
            db.session.add(admin)
            db.session.commit()
            admin_id = admin.id
        try:
            client = app.test_client()
            with client.session_transaction() as session:
                session.update(_user_id=str(admin_id), _fresh=True)
            client.post('/admin/contacts/delete-bulk', data={'ids': [str(self.gone_id)]})
            self.assertEqual(self.occurrences(self.main), [])
            with app.app_context():
                self.assertIsNotNone(db.session.get(Ticket, self.tickets['main']))
        finally:
            with app.app_context():
                db.session.delete(db.session.get(Employee, admin_id))
                db.session.commit()

    def test_non_manager_may_not_delete(self):
        with app.app_context():
            plain = Employee(username=f'del-plain-{self.suffix}', email=f'del-plain-{self.suffix}@example.invalid')
            plain.set_password('x' * 12)
            db.session.add(plain)
            db.session.commit()
            plain_id = plain.id
        try:
            client = app.test_client()
            with client.session_transaction() as session:
                session.update(_user_id=str(plain_id), _fresh=True)
            self.assertEqual(client.post(f'/manager/contacts/{self.gone_id}/delete').status_code, 403)
            with app.app_context():
                self.assertIsNotNone(db.session.get(Contact, self.gone_id))
        finally:
            with app.app_context():
                db.session.delete(db.session.get(Employee, plain_id))
                db.session.commit()


class ContactDeleteDialogTest(unittest.TestCase):
    """The delete dialogs of the contact page offer the choice and name the limits."""

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            manager = Employee(username='dlg-mgr', email='dlg-mgr@example.invalid', is_manager=True, is_admin=True)
            manager.set_password('x' * 12)
            contact = Contact(name='Dialog Person', email='dialog@example.invalid')
            contact.set_password('x' * 12)
            db.session.add_all([manager, contact])
            db.session.commit()
            cls.manager_id, cls.contact_id = manager.id, contact.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.delete(db.session.get(Contact, cls.contact_id))
            db.session.delete(db.session.get(Employee, cls.manager_id))
            db.session.commit()

    def page(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.manager_id), _fresh=True)
        return client.get('/manager/contacts').get_data(as_text=True)

    def test_single_delete_opens_a_dialog_with_the_choice(self):
        html = self.page()
        self.assertIn('id="deleteContactModal"', html)
        modal = html[html.index('id="deleteContactModal"'):]
        modal = modal[:modal.index('<!--')] if '<!--' in modal else modal
        self.assertIn('name="delete_tickets"', modal)
        self.assertRegex(html, r'data-bs-target="#deleteContactModal"[^>]*data-delete-url="/manager/contacts/%d/delete"' % self.contact_id)

    def test_bulk_dialog_has_the_choice_too(self):
        html = self.page()
        modal = html[html.index('id="bulkDeleteContactModal"'):]
        self.assertIn('name="delete_tickets"', modal[:modal.index('<!-- Edit Contact Modal')])

    def test_choice_is_off_by_default_and_limits_are_named(self):
        html = self.page()
        for match in re.finditer(r'<input[^>]*name="delete_tickets"[^>]*>', html):
            self.assertNotIn('checked', match.group(0))
        self.assertIn('Names and addresses written into a text are not changed', html)


class ContainerWidthTest(unittest.TestCase):
    """On big windows the page uses up to 1500 pixels instead of 1320, with 24 pixels of space at each side;
    smaller windows are unchanged."""

    css = (Path(__file__).resolve().parent.parent / 'static' / 'style.css').read_text()

    def test_container_is_wider_from_1400_pixels(self):
        self.assertRegex(self.css, r'@media \(min-width: 1400px\)\s*\{\s*\.container-xl\s*\{[^}]*max-width:\s*1500px')

    def test_container_keeps_space_at_both_sides(self):
        self.assertRegex(self.css, r'@media \(min-width: 1400px\)\s*\{\s*\.container-xl\s*\{[^}]*--bs-gutter-x:\s*3rem')

    def test_no_other_container_rule_narrows_it(self):
        self.assertEqual(len(re.findall(r'\.container-xl\s*\{', self.css)), 1)

    def test_navbar_and_page_share_the_container(self):
        base = (Path(__file__).resolve().parent.parent / 'templates' / 'base.html').read_text()
        self.assertEqual(base.count('<div class="container-xl">'), 2)   # top bar and page: the same width


class TodoBookmarkletContractTest(unittest.TestCase):
    """The Todo app's bookmarklet reads the open ticket page: the number from the address, the title from
    ``.ticket-main .card-header h5`` (or ``#internalTitleInput``) and the project from ``#projectSelect``.
    If this page changes, the bookmarklet breaks without a message, so these are guarded here."""

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='bm-staff', email='bm-staff@example.invalid', is_admin=True)
            staff.set_password('x' * 12)
            project = Project(name='Bookmarklet Project')
            db.session.add_all([staff, project])
            db.session.commit()
            plain = Ticket(submitter_email='bm@example.invalid', subject='Bookmarklet subject', body='<p>x</p>',
                           project_id=project.id)
            titled = Ticket(submitter_email='bm@example.invalid', subject='Bookmarklet other', body='<p>x</p>',
                            internal_title='Bookmarklet internal title')
            db.session.add_all([plain, titled])
            db.session.commit()
            cls.staff_id, cls.project_id, cls.plain_id, cls.titled_id = staff.id, project.id, plain.id, titled.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            for ticket_id in (cls.plain_id, cls.titled_id):
                taskify._hard_delete_ticket(ticket_id)
            db.session.delete(db.session.get(Project, cls.project_id))
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.commit()

    def page(self, ticket_id):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        response = client.get(f'/tickets/{ticket_id}')
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    @staticmethod
    def read(html):
        """What the bookmarklet sees: heading text, value of #internalTitleInput, selected text of #projectSelect."""
        from html.parser import HTMLParser

        class Reader(HTMLParser):
            def __init__(self):
                super().__init__()
                self.stack, self.heading, self.internal, self.project = [], None, None, None
                self.in_h5 = self.in_select = self.in_option = False
                self.option_selected = False
                self.select_found = self.input_found = False

            def handle_starttag(self, tag, attrs):
                a = dict(attrs)
                classes = (a.get('class') or '').split()
                if tag not in ('input', 'br', 'img', 'meta', 'link', 'hr'):
                    self.stack.append((tag, classes))
                if tag == 'h5' and self.heading is None and any('ticket-main' in c for _, c in self.stack) \
                        and any('card-header' in c for _, c in self.stack):
                    self.in_h5, self.heading = True, ''
                if tag == 'input' and a.get('id') == 'internalTitleInput':
                    self.input_found, self.internal = True, (a.get('value') or '').strip()
                if tag == 'select' and a.get('id') == 'projectSelect':
                    self.in_select, self.select_found, self.project = True, True, ''
                if tag == 'option' and self.in_select:
                    self.in_option, self.option_selected = True, 'selected' in a
                    self.option_text = ''

            def handle_endtag(self, tag):
                if tag == 'h5':
                    self.in_h5 = False
                if tag == 'option' and self.in_select and self.in_option:
                    if self.option_selected:
                        self.project = self.option_text.strip()
                    self.in_option = False
                if tag == 'select':
                    self.in_select = False
                if self.stack and self.stack[-1][0] == tag:
                    self.stack.pop()

            def handle_data(self, data):
                if self.in_h5:
                    self.heading += data
                if self.in_option:
                    self.option_text += data

        reader = Reader()
        reader.feed(html)
        return reader

    def test_title_is_in_the_header_of_the_main_column(self):
        reader = self.read(self.page(self.plain_id))
        self.assertEqual(reader.heading.strip(), 'Bookmarklet subject')

    def test_internal_title_field_exists_and_is_empty_without_one(self):
        reader = self.read(self.page(self.plain_id))
        self.assertTrue(reader.input_found)
        self.assertEqual(reader.internal, '')

    def test_internal_title_field_carries_the_title(self):
        reader = self.read(self.page(self.titled_id))
        self.assertEqual(reader.internal, 'Bookmarklet internal title')
        self.assertEqual(reader.heading.strip(), 'Bookmarklet other')

    def test_project_select_shows_the_chosen_project(self):
        reader = self.read(self.page(self.plain_id))
        self.assertTrue(reader.select_found)
        self.assertEqual(reader.project, 'Bookmarklet Project')

    def test_ticket_without_project_has_an_empty_value(self):
        html = self.page(self.titled_id)
        select = html[html.index('id="projectSelect"'):]
        select = select[:select.index('</select>')]
        self.assertNotRegex(select, r'<option value="\d+"\s+selected')
        self.assertRegex(select, r'<option value="">')


class DashTopRowTest(unittest.TestCase):
    """On big windows the key figures stand beside the heatmap instead of below it. Without the heatmap
    nothing changes, and the part that is refreshed live stays one element."""

    css = (Path(__file__).resolve().parent.parent / 'static' / 'style.css').read_text()

    @classmethod
    def setUpClass(cls):
        with app.app_context():
            staff = Employee(username='top-staff', email='top-staff@example.invalid', is_admin=True)
            staff.set_password('x' * 12)
            db.session.add(staff)
            db.session.commit()
            cls.staff_id = staff.id

    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.delete(db.session.get(Employee, cls.staff_id))
            db.session.commit()

    def client(self):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(_user_id=str(self.staff_id), _fresh=True)
        return client

    def page(self, heatmap):
        client = self.client()
        with app.app_context():
            employee = db.session.get(Employee, self.staff_id)
            employee.set_pref('show_heatmap', heatmap)
            db.session.commit()
        return client.get('/dashboard').get_data(as_text=True)

    def test_heatmap_and_figures_share_one_row(self):
        html = self.page(True)
        top = html[html.index('class="dash-top has-heatmap"'):html.index('class="dash-grid')]
        self.assertLess(top.index('Ticket Activity'), top.index('data-live-region="stats"'))

    def test_without_heatmap_the_row_has_no_second_column(self):
        self.assertNotIn('has-heatmap', self.page(False))
        self.assertIn('dash-top', self.page(False))

    def test_live_region_stays_one_element(self):
        for heatmap in (True, False):
            self.assertEqual(self.page(heatmap).count('data-live-region="stats"'), 1)

    def test_two_columns_only_on_big_windows(self):
        self.assertRegex(self.css, r'@media \(min-width: 1400px\)\s*\{[^@]*\.dash-top\.has-heatmap\s*\{[^}]*display:\s*grid')

    def test_figures_form_a_narrow_block_of_two_columns(self):
        self.assertRegex(self.css, r'\.dash-top\.has-heatmap \.stat-strip > \*\s*\{[^}]*flex:\s*0 0 50%')
        self.assertRegex(self.css, r'\.dash-top\.has-heatmap \.stat-strip > :first-child\s*\{[^}]*flex-basis:\s*100%')


if __name__ == '__main__':
    unittest.main()
