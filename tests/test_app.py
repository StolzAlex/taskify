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
from models import Attachment, Contact, Employee, Project, Message, Ticket, TicketWatch  # noqa: E402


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


if __name__ == '__main__':
    unittest.main()
