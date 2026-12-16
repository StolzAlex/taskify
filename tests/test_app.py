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
             'INBOUND_', 'MAIL_', 'MANTIS_', 'NEW_TICKET_', 'PUBLIC_', 'TASKIFY_', 'CUSTOMER_')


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
from models import Customer, Employee, Group, Ticket     # noqa: E402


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
            group = Group(name='Testprojekt')
            customer = Customer(name='Kunde', email='kunde@example.invalid',
                                created_by_id=admin.id)
            customer.set_password('x' * 12)
            customer.groups.append(group)
            db.session.add(customer)
            db.session.commit()
            ticket = Ticket(submitter_email=customer.email, subject='Testticket', body='<p>x</p>',
                            group_id=group.id)
            db.session.add(ticket)
            db.session.commit()
            cls.admin_id, cls.customer_id = admin.id, customer.id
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
                ('routes', sorted(f'{r.rule} {r.endpoint} {",".join(sorted(r.methods))}'
                                  for r in app.url_map.iter_rules())),
                ('commands', sorted(app.cli.commands)),
                ('before_request', [f.__name__ for f in app.before_request_funcs.get(None, [])]),
                ('template_names', sorted([*app.jinja_env.globals, *app.jinja_env.filters]))):
            self.assertEqual(_snapshot(key, value), value, key)

    def test_pages_render(self):
        t, token = self.ticket_id, self.token
        pages = {
            'anonymous': (self.client(), ['/login', '/healthz']),
            'customer': (self.client(customer_id=self.customer_id),
                         ['/', '/customer/dashboard', f'/status/{token}', '/customer/help']),
            'admin': (self.admin(), ['/', '/dashboard', f'/tickets/{t}', '/search?q=Test', '/help',
                                     '/settings/ai', '/admin/employees', '/admin/mail-domains',
                                     '/admin/mail-test', '/admin/mantis-sync', '/admin/tests',
                                     '/manager/customers']),
        }
        app.config['AI_ENABLED'] = True
        for who, (client, urls) in pages.items():
            for url in urls:
                with self.subTest(who=who, url=url):
                    self.assertEqual(client.get(url).status_code, 200)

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
