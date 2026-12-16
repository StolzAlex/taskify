import json
import uuid
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from sqlalchemy import event
from sqlalchemy.orm import validates
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime, MEDIUMTEXT
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config

db = SQLAlchemy()

# Prefix of all table names, so Taskify can share a database with another application
PREFIX = Config.TABLE_PREFIX


def _name(table):
    return PREFIX + table


# MySQL/MariaDB: TEXT ends at 64 KB, and DATETIME drops the fraction of a second
LongText = db.Text().with_variant(MEDIUMTEXT(), 'mysql', 'mariadb')
Timestamp = db.DateTime().with_variant(MySQLDateTime(fsp=6), 'mysql', 'mariadb')


# Projects an employee is responsible for: their unassigned tickets count as "Mine"
employee_groups = db.Table(
    _name('employee_groups'),
    db.Column('employee_id', db.Integer, db.ForeignKey(_name('employees.id')), primary_key=True),
    db.Column('group_id',    db.Integer, db.ForeignKey(_name('groups.id')),    primary_key=True),
)


class Employee(UserMixin, db.Model):
    __tablename__ = _name('employees')

    # SQLite would hand the number of a deleted row to the next one, and with it
    # the old sessions and links
    __table_args__ = {'sqlite_autoincrement': True}

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=True)  # nullable for GitHub-only accounts
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    is_manager = db.Column(db.Boolean, default=False, nullable=False, server_default='0')
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    github_id = db.Column(db.String(50), unique=True, nullable=True)
    github_login = db.Column(db.String(100), nullable=True)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)
    preferences = db.Column(LongText, nullable=True)
    # When the account was last used (to the hour); not recorded before this existed
    last_seen_at = db.Column(Timestamp, nullable=True)
    setup_token = db.Column(db.String(64), nullable=True)
    setup_token_expires = db.Column(Timestamp, nullable=True)
    mantis_imported = db.Column(db.Boolean, default=False, nullable=False, server_default='0')
    # Admins can switch the AI functions off for single employees
    ai_enabled = db.Column(db.Boolean, default=True, nullable=False, server_default=db.true())

    messages = db.relationship('Message', backref='author', lazy='dynamic')
    assignments = db.relationship('Assignment', backref='employee', lazy='dynamic')
    responsible_projects = db.relationship('Group', secondary=employee_groups,
                                           backref='responsible_employees')

    def get_pref(self, key, default=None):
        try:
            return json.loads(self.preferences or '{}').get(key, default)
        except Exception:
            return default

    def set_pref(self, key, value):
        try:
            prefs = json.loads(self.preferences or '{}')
        except Exception:
            prefs = {}
        prefs[key] = value
        self.preferences = json.dumps(prefs)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password, method='scrypt')

    def check_password(self, password):
        if self.password_hash is None:
            return False
        return check_password_hash(self.password_hash, password)

    def get_id(self):
        return str(self.id)


customer_groups = db.Table(
    _name('customer_groups'),
    db.Column('customer_id', db.Integer, db.ForeignKey(_name('customers.id')), primary_key=True),
    db.Column('group_id',    db.Integer, db.ForeignKey(_name('groups.id')),    primary_key=True),
)


class Group(db.Model):
    __tablename__ = _name('groups')

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(120), unique=True, nullable=False)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)
    # Whether its customers see each other's tickets; off, everybody sees their own
    shared_tickets = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    publisher_id = db.Column(db.Integer, db.ForeignKey(_name('publishers.id')), nullable=True)
    publisher = db.relationship('Publisher', backref='projects')


class Publisher(db.Model):
    """The company staff work for: people and projects belong to it. It sorts
    them only; what somebody may see still depends on their projects."""
    __tablename__ = _name('publishers')

    id         = db.Column(db.Integer, primary_key=True)
    name       = db.Column(db.String(120), unique=True, nullable=False)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)


class CustomerEmail(db.Model):
    """A further address of a customer, stored in lower case."""
    __tablename__ = _name('customer_emails')

    id          = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey(_name('customers.id')), nullable=False)
    email       = db.Column(db.String(120), unique=True, nullable=False)


class Customer(db.Model):
    __tablename__ = _name('customers')
    __table_args__ = {'sqlite_autoincrement': True}

    id                  = db.Column(db.Integer, primary_key=True)
    email               = db.Column(db.String(120), unique=True, nullable=False)
    name                = db.Column(db.String(120), nullable=False)
    password_hash       = db.Column(db.String(256), nullable=False)
    is_active           = db.Column(db.Boolean, default=True, nullable=False)
    created_by_id       = db.Column(db.Integer, db.ForeignKey(_name('employees.id')), nullable=True)
    created_at          = db.Column(Timestamp, default=datetime.utcnow, nullable=False)
    # When the account was last used (to the hour); not recorded before this existed
    last_seen_at = db.Column(Timestamp, nullable=True)
    setup_token         = db.Column(db.String(64), nullable=True)
    setup_token_expires = db.Column(Timestamp, nullable=True)
    mantis_imported     = db.Column(db.Boolean, default=False, nullable=False, server_default='0')
    # When the last link to set a password was sent to them
    invited_at          = db.Column(Timestamp, nullable=True)
    publisher_id        = db.Column(db.Integer, db.ForeignKey(_name('publishers.id')), nullable=True)

    publisher  = db.relationship('Publisher', backref='people')

    created_by = db.relationship('Employee', backref='created_customers')
    groups     = db.relationship('Group', secondary=customer_groups, backref='customers')
    # Private or old addresses; staff enter them. Login stays with ``email``.
    other_emails = db.relationship('CustomerEmail', backref='customer',
                                   cascade='all, delete-orphan')

    @property
    def all_emails(self):
        return [self.email.strip().lower()] + [row.email for row in self.other_emails]

    @property
    def can_be_invited(self):
        """Nobody has sent them a link yet, and they do not use the account."""
        return bool(self.is_active and not self.invited_at and not self.last_seen_at)

    @property
    def shared_groups(self):
        """The projects whose tickets this customer may see, also those of others."""
        return [g for g in self.groups if g.shared_tickets]

    def owns(self, address):
        return (address or '').strip().lower() in self.all_emails

    def set_password(self, p):
        self.password_hash = generate_password_hash(p, method='scrypt')

    def check_password(self, p):
        return check_password_hash(self.password_hash, p)


class Ticket(db.Model):
    __tablename__ = _name('tickets')
    __table_args__ = {'sqlite_autoincrement': True}

    id = db.Column(db.Integer, primary_key=True)
    token = db.Column(db.String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()))
    submitter_email = db.Column(db.String(120), nullable=False)
    subject = db.Column(db.String(200), nullable=False)
    body = db.Column(LongText, nullable=False)
    status = db.Column(db.String(20), nullable=False, default='open')
    locale = db.Column(db.String(10), nullable=False, default='en', server_default='en')
    github_sync = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    internal_title = db.Column(db.String(200), nullable=True)
    # Number in the former MantisBT; old links lead here by it
    mantis_id = db.Column(db.Integer, nullable=True)
    # For staff only: customers neither see the ticket nor get mail about it
    is_internal = db.Column(db.Boolean, nullable=False, default=False, server_default='0')
    github_pr_url = db.Column(db.String(500), nullable=True)
    github_pr_title = db.Column(db.String(500), nullable=True)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(Timestamp, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
    satisfaction_rating       = db.Column(db.Integer, nullable=True)
    satisfaction_comment      = db.Column(LongText, nullable=True)
    satisfaction_submitted_at = db.Column(Timestamp, nullable=True)

    group_id = db.Column(db.Integer, db.ForeignKey(_name('groups.id')), nullable=True)

    messages = db.relationship('Message', backref='ticket', lazy='dynamic', order_by='Message.created_at')
    attachments = db.relationship('Attachment', backref='ticket', lazy='dynamic')
    assignment = db.relationship('Assignment', backref='ticket', uselist=False)
    group = db.relationship('Group', backref=db.backref('tickets', lazy='dynamic'))
    events = db.relationship('TicketEvent', backref='ticket', lazy='dynamic',
                             order_by='TicketEvent.created_at')
    watches = db.relationship('TicketWatch', backref='ticket', lazy='dynamic',
                              cascade='all, delete-orphan')

    STATUS_CHOICES = ['open', 'in_progress', 'resolved', 'closed']

    @validates('submitter_email')
    def _lower_address(self, key, address):
        # one spelling, so that the index finds all tickets of an address
        return address.strip().lower() if address else address

    @property
    def status_badge(self):
        badges = {
            'open': 'secondary',
            'in_progress': 'primary',
            'resolved': 'success',
            'closed': 'dark',
        }
        return badges.get(self.status, 'secondary')

    @property
    def assignee(self):
        if self.assignment:
            return self.assignment.employee
        return None


class Assignment(db.Model):
    __tablename__ = _name('assignments')

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey(_name('tickets.id')), nullable=False, unique=True)
    employee_id = db.Column(db.Integer, db.ForeignKey(_name('employees.id')), nullable=False)
    assigned_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)


class Message(db.Model):
    __tablename__ = _name('messages')

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey(_name('tickets.id')), nullable=False)
    employee_id = db.Column(db.Integer, db.ForeignKey(_name('employees.id')), nullable=True)  # None for customer replies
    body = db.Column(LongText, nullable=False)
    is_customer_visible = db.Column(db.Boolean, default=False, nullable=False, server_default='0')
    is_customer_reply = db.Column(db.Boolean, default=False, nullable=False, server_default='0')
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)
    edited_at = db.Column(Timestamp, nullable=True)
    from_mailbox = db.Column(db.Boolean, nullable=True)   # sent from the support mailbox
    sender_email = db.Column(db.String(255), nullable=True)   # of a customer reply, if known
    author_name = db.Column(db.String(120), nullable=True)    # of an author without an account

    attachments = db.relationship('Attachment', backref='message', lazy='dynamic')


class TicketEvent(db.Model):
    __tablename__ = _name('ticket_events')

    id          = db.Column(db.Integer, primary_key=True)
    ticket_id   = db.Column(db.Integer, db.ForeignKey(_name('tickets.id')), nullable=False)
    employee_id = db.Column(db.Integer, db.ForeignKey(_name('employees.id')), nullable=True)
    event_type  = db.Column(db.String(50),  nullable=False)  # status|assignment|github_link|attachment|customer_reply
    from_value  = db.Column(db.String(500), nullable=True)
    to_value    = db.Column(db.String(500), nullable=True)
    created_at  = db.Column(Timestamp, default=datetime.utcnow, nullable=False)

    actor = db.relationship('Employee')


class TicketWatch(db.Model):
    __tablename__ = _name('ticket_watches')
    id          = db.Column(db.Integer, primary_key=True)
    ticket_id   = db.Column(db.Integer, db.ForeignKey(_name('tickets.id')), nullable=False)
    employee_id = db.Column(db.Integer, db.ForeignKey(_name('employees.id')), nullable=True)
    customer_id = db.Column(db.Integer, db.ForeignKey(_name('customers.id')), nullable=True)
    created_at  = db.Column(Timestamp, default=datetime.utcnow, nullable=False)
    __table_args__ = (
        db.UniqueConstraint('ticket_id', 'employee_id'),
        db.UniqueConstraint('ticket_id', 'customer_id'),
    )
    employee = db.relationship('Employee', backref='watches')
    customer = db.relationship('Customer', backref='watches')


class InlineImage(db.Model):
    """An image pasted into a rich-text body; the file lives in uploads/<ticket_id>/inline/."""
    __tablename__ = _name('inline_images')

    id = db.Column(db.String(32), primary_key=True)            # uuid4 hex, unguessable
    ticket_id = db.Column(db.Integer, db.ForeignKey(_name('tickets.id')), nullable=False, index=True)
    ext = db.Column(db.String(5), nullable=False)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)


class InboundMail(db.Model):
    """One incoming mail: how often it failed, or when it was turned into a ticket or reply."""
    __tablename__ = _name('inbound_mails')

    key          = db.Column(db.String(64), primary_key=True)   # hash identifying the mail
    ticket_id    = db.Column(db.Integer, nullable=True)         # where the mail ended up
    conversation = db.Column(db.String(64), nullable=True, index=True)  # hash of the mail thread
    files_fetched = db.Column(db.Boolean, nullable=True)        # images and attachments imported
    attempts     = db.Column(db.Integer, nullable=False, default=0)
    processed_at = db.Column(Timestamp, nullable=True)
    created_at   = db.Column(Timestamp, default=datetime.utcnow, nullable=False)


class MailDomain(db.Model):
    """A domain whose senders may open tickets by mail although they have no account."""
    __tablename__ = _name('mail_domains')

    domain     = db.Column(db.String(253), primary_key=True)    # lower case, without "@"
    # The project mails from this domain belong to, if staff have said so
    group_id   = db.Column(db.Integer, db.ForeignKey(_name('groups.id')), nullable=True)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)

    group = db.relationship('Group')


class Attachment(db.Model):
    __tablename__ = _name('attachments')

    id = db.Column(db.Integer, primary_key=True)
    ticket_id = db.Column(db.Integer, db.ForeignKey(_name('tickets.id')), nullable=False)
    message_id = db.Column(db.Integer, db.ForeignKey(_name('messages.id')), nullable=True)
    filename = db.Column(db.String(200), nullable=False)       # UUID name on disk
    original_filename = db.Column(db.String(200), nullable=False)
    size = db.Column(db.Integer, nullable=False)
    created_at = db.Column(Timestamp, default=datetime.utcnow, nullable=False)


# What the pages search by. Without these every list, thread and count reads the
# whole table. MySQL indexes foreign keys itself, SQLite and PostgreSQL do not.
def _index(model, *columns, unique=False):
    table = model if isinstance(model, db.Table) else model.__table__
    kind = 'uq' if unique else 'ix'
    db.Index(f'{kind}_{table.name}_{"_".join(columns)}', *(table.c[c] for c in columns),
             unique=unique)


_index(Ticket, 'mantis_id', unique=True)     # an issue is imported once
_index(Ticket, 'submitter_email', 'updated_at')
_index(Ticket, 'group_id', 'status')
_index(Ticket, 'status', 'updated_at')
_index(Ticket, 'updated_at')
_index(Ticket, 'created_at')
_index(Ticket, 'satisfaction_rating')
_index(Message, 'ticket_id', 'created_at')
_index(Message, 'ticket_id', 'is_customer_visible')
_index(Attachment, 'ticket_id', 'filename')
_index(Attachment, 'message_id')
_index(TicketEvent, 'ticket_id', 'created_at')
_index(TicketEvent, 'created_at')
_index(TicketWatch, 'employee_id')
_index(TicketWatch, 'customer_id')
_index(Assignment, 'employee_id')
_index(CustomerEmail, 'customer_id')
_index(customer_groups, 'group_id')
_index(employee_groups, 'group_id')
_index(InboundMail, 'ticket_id')

# utf8mb4 even where the shared database defaults to something else
for _table in db.metadata.tables.values():
    _table.dialect_options['mysql']['engine'] = 'InnoDB'
    _table.dialect_options['mysql']['charset'] = 'utf8mb4'


# Free-text columns that may be cut off. Unlike SQLite, a database server rejects
# values longer than the column (a long mail subject, for instance).
TRUNCATABLE = {
    Customer: ('name',),
    Ticket: ('subject', 'internal_title', 'github_pr_title'),
    Message: ('author_name',),
    TicketEvent: ('from_value', 'to_value'),
    Attachment: ('original_filename',),
}


def fit(column, value):
    length = getattr(column.type, 'length', None)
    return value[:length] if length and isinstance(value, str) else value


def _fit_row(mapper, connection, target):
    if connection.dialect.name == 'sqlite':
        return
    for key in TRUNCATABLE[type(target)]:
        value = getattr(target, key)
        if value != (short := fit(mapper.columns[key], value)):
            setattr(target, key, short)


for _model in TRUNCATABLE:
    event.listen(_model, 'before_insert', _fit_row)
    event.listen(_model, 'before_update', _fit_row)
