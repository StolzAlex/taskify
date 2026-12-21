"""Outgoing e-mail: sending, the copy in "Sent Items" and the notifications about tickets."""
import email.utils
import base64
import hashlib
import os
from contextvars import ContextVar
import re
import secrets
import time
from datetime import datetime, timedelta
import requests as http_requests
import mimetypes
from flask import flash
from flask_mail import Message as MailMessage
from flask_babel import gettext as _, get_locale, force_locale
from markupsafe import escape, Markup
from models import db, Employee, Customer, CustomerEmail, Ticket, Attachment, TicketEvent, TicketWatch, InboundMail
import app as core
from app import app, mail
import inbound


# ---------------------------------------------------------------------------
# Email helpers
# ---------------------------------------------------------------------------

def mail_sender(author=None):
    """Sender of outgoing mails as ``(name, address)``; the name is never empty.

    MAIL_SENDER_NAME wins over a name given as ``Name <address>`` in
    MAIL_DEFAULT_SENDER; without either, APP_NAME is used. ``author`` is the
    employee whose reply is being mailed: shown in the name, never the address.
    """
    raw = (app.config.get('MAIL_DEFAULT_SENDER') or '').strip()
    embedded, address = '', raw
    if raw.endswith('>') and '<' in raw:
        embedded, address = raw[:-1].rsplit('<', 1)
    name = next((n for n in (
        (app.config.get('MAIL_SENDER_NAME') or '').strip(),
        embedded.strip().strip('"').strip(),
        (app.config.get('APP_NAME') or '').strip(),
    ) if n), 'Taskify')
    if author:
        name = f'{author} ({name})'
    # Line breaks would end the From header
    return ' '.join(name.split()), address.strip()


def _flask_mail_sender(author=None):
    """``mail_sender(author)`` as the string Flask-Mail expects.

    The name is quoted (it may contain commas) but not encoded: Flask-Mail
    encodes it itself, so ``formataddr`` would encode umlauts twice.
    """
    name, address = mail_sender(author)
    quoted = name.replace('\\', '\\\\').replace('"', '\\"')
    return f'"{quoted}" <{address}>'


def thread_key(ticket):
    """What the mails of a ticket refer to (``_thread_headers``), without the
    domain. Answers carry it, which proves the ticket (``_referenced_ticket``)."""
    return f'ticket-{hashlib.sha256(ticket.token.encode()).hexdigest()[:24]}'


def _thread_headers(ticket):
    """Makes mail programs show all mails of a ticket as one thread, also after
    its subject changed: each one refers to the same first message, which was
    never sent. Built from the token, so it is unique and does not give it away."""
    domain = mail_sender()[1].rpartition('@')[2] or 'taskify.invalid'
    first = f'<{thread_key(ticket)}@{domain}>'
    return {'In-Reply-To': first, 'References': first}


def send_email(subject, recipients, body_text, body_html=None, silent=False, files=None,
               author=None, allow_own=False, headers=None, sent_copy=False, ticket=None):
    """Send an email and flash the result unless silent=True.

    silent=True is used for background notifications (watchers, customer-side
    triggers) where no employee UI is present to show the flash.
    ``allow_own`` is only for the new-ticket notification, which the pollers
    recognise and neither answer nor turn into a ticket.
    ``sent_copy`` puts a copy into "Sent Items" of the support mailbox.
    ``ticket`` is the one the mail is about, to keep its mails together.
    """
    own = [] if allow_own else [r for r in recipients if core._is_own_address(r)]
    if own:
        app.logger.warning(f'Not mailing our own address(es) {own} (mail loop): {subject}')
        recipients = [r for r in recipients if r not in own]
        if not recipients:
            return False
    try:
        msg = MailMessage(subject=subject, recipients=recipients, body=body_text,
                          html=body_html,
                          sender=_flask_mail_sender(author),
                          extra_headers={**core._AUTOMATIC_HEADERS,
                                         **(_thread_headers(ticket) if ticket else {}),
                                         **(headers or {})})
        for name, content_type, data in (files.files if files else []):
            msg.attach(name, content_type, data)
        mail.send(msg)
        if app.config.get('MAIL_SUPPRESS_SEND') or app.config.get('TESTING'):
            app.logger.info(f'Email suppressed (MAIL_SUPPRESS_SEND) to {recipients}: {subject}')
            if not silent:
                flash(_('Email to %(addr)s was suppressed (MAIL_SUPPRESS_SEND is enabled).',
                        addr=', '.join(recipients)), 'warning')
            return False
        app.logger.info(f'Email sent to {recipients}: {subject}')
        if not silent:
            flash(_('Email sent to %(addr)s.', addr=', '.join(recipients)), 'info')
        if sent_copy and _sent_copy_enabled() and not _copy_to_sent_items(msg, author) \
                and not silent:
            flash(_('The e-mail was sent, but no copy could be put into "Sent Items".'),
                  'warning')
        return True
    except Exception as e:
        server = f"{app.config.get('MAIL_SERVER')}:{app.config.get('MAIL_PORT')}"
        app.logger.error(f'Email send failed (server={server}, suppress={app.config.get("MAIL_SUPPRESS_SEND")}): {e}')
        if not silent:
            flash(_('Email to %(addr)s could not be sent (%(error)s).',
                    addr=', '.join(recipients), error=str(e)), 'danger')
        return False


def _sent_copy_enabled():
    return bool(app.config['MAIL_SENT_COPY']
                and all((app.config.get(key) or '').strip() for key in
                        ('GRAPH_MAILBOX', 'AZURE_TENANT_ID', 'AZURE_CLIENT_ID',
                         'AZURE_CLIENT_SECRET')))


_GRAPH_SMALL_ATTACHMENT = 3 * 1024 * 1024     # larger ones need an upload session
_GRAPH_UPLOAD_CHUNK = 10 * 320 * 1024         # Graph wants multiples of 320 KiB


def _copy_to_sent_items(msg, author=None):
    """Store a mail sent by SMTP in "Sent Items" of the support mailbox. Nothing
    is sent by this. Returns False if there is no complete copy; never raises."""
    try:
        headers, root = inbound._graph_connect()
        name, address = mail_sender(author)
        now = datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')
        resp = http_requests.post(f'{root}/mailFolders/sentitems/messages', headers=headers,
                                  timeout=20, json={
            'subject': msg.subject,
            'body': ({'contentType': 'HTML', 'content': msg.html} if msg.html
                     else {'contentType': 'Text', 'content': msg.body}),
            'from': {'emailAddress': {'name': name, 'address': address}},
            'toRecipients': [{'emailAddress': {'address': r}} for r in msg.recipients],
            'internetMessageId': msg.msgId,      # answers refer to the mail that went out
            'isRead': True,
            # Keeps the mail import from taking the copy for a new answer
            'internetMessageHeaders': [{'name': 'X-Taskify-Mail', 'value': 'yes'}],
            'singleValueExtendedProperties': [
                {'id': 'Integer 0x0E07', 'value': '1'},        # not a draft
                {'id': 'SystemTime 0x0039', 'value': now},     # sent
                {'id': 'SystemTime 0x0E06', 'value': now},     # received
            ],
        })
        resp.raise_for_status()
        created = resp.json()
        # Second safeguard against importing it: noted as dealt with
        key = inbound._graph_key(created)
        if not db.session.get(InboundMail, key):
            db.session.add(InboundMail(key=key, processed_at=datetime.utcnow()))
            db.session.commit()
        for attachment in msg.attachments:
            _graph_attach(f"{root}/messages/{created['id']}", headers, attachment.filename,
                          attachment.content_type, attachment.data)
        return True
    except Exception:
        db.session.rollback()
        app.logger.exception(f'[Graph] No copy in "Sent Items": {msg.subject}')
        return False


def _graph_attach(url, headers, name, content_type, data):
    """Add a file to a mail in the mailbox."""
    if len(data) < _GRAPH_SMALL_ATTACHMENT:
        http_requests.post(f'{url}/attachments', headers=headers, timeout=60, json={
            '@odata.type': '#microsoft.graph.fileAttachment', 'name': name,
            'contentType': content_type,
            'contentBytes': base64.b64encode(data).decode('ascii'),
        }).raise_for_status()
        return
    resp = http_requests.post(
        f'{url}/attachments/createUploadSession', headers=headers, timeout=20,
        json={'AttachmentItem': {'attachmentType': 'file', 'name': name, 'size': len(data)}})
    resp.raise_for_status()
    upload = resp.json()['uploadUrl']
    for start in range(0, len(data), _GRAPH_UPLOAD_CHUNK):
        chunk = data[start:start + _GRAPH_UPLOAD_CHUNK]
        # The upload address carries its own authorisation: no token here
        http_requests.put(upload, data=chunk, timeout=60, headers={
            'Content-Type': 'application/octet-stream',
            'Content-Range': f'bytes {start}-{start + len(chunk) - 1}/{len(data)}',
        }).raise_for_status()


_MAIL_ATTACHMENT_LIMIT = 10 * 1024 * 1024   # all files of one e-mail together


class MailFiles:
    """Files attached to a customer e-mail; ``skipped`` counts those over the limit."""
    def __init__(self, files=None, skipped=0):
        self.files = files or []
        self.skipped = skipped


def _message_mail_files(msg):
    """Collect the editor images and attachments of a message for an e-mail."""
    candidates = []   # (name, path)
    folder = os.path.join(app.config['UPLOAD_FOLDER'], str(msg.ticket_id))
    for n, m in enumerate(core._INLINE_URL_RE.finditer(msg.body or ''), 1):
        candidates.append((f'image-{n}.{m.group(2)}',
                           os.path.join(folder, 'inline', f'{m.group(1)}.{m.group(2)}')))
    for att in msg.attachments.all():
        candidates.append((att.original_filename, os.path.join(folder, att.filename)))
    files, total, skipped = [], 0, 0
    for name, path in candidates:
        try:
            size = os.path.getsize(path)
            if total + size > _MAIL_ATTACHMENT_LIMIT:
                skipped += 1
                continue
            with open(path, 'rb') as fh:
                data = fh.read()
        except OSError:
            continue
        total += size
        files.append((name, mimetypes.guess_type(name)[0] or 'application/octet-stream', data))
    return MailFiles(files, skipped)


def _over_sender_limit(ticket):
    """True if this address opened so many tickets lately that we stop answering.

    Ends loops with systems that don't mark their automatic mails, and keeps the
    public form from flooding a stranger's mailbox.
    """
    recent = Ticket.query.filter(
        Ticket.submitter_email == ticket.submitter_email.lower(),
        Ticket.created_at >= datetime.utcnow() - timedelta(hours=1),
    ).count()
    return recent > app.config['CONFIRMATION_LIMIT_PER_HOUR']


_MAIL_STATUS_COLOURS = {'open': '#b57803', 'in_progress': '#1873a8',
                        'resolved': '#237a50', 'closed': '#667085'}


def _mail_message_html(body, image_text=None):
    """The HTML of a message as it can be shown in a mail: images are only named
    (by the name of the attached file, or ``image_text`` if none is attached),
    lists and paragraphs carry their own styles."""
    number = 0

    def image(match):
        nonlocal number
        if image_text:
            return f'<em>[{escape(image_text)}]</em>'
        inline = core._INLINE_URL_RE.search(match.group(0))
        if not inline:
            return ''
        number += 1           # the names of _message_mail_files
        return f'<em>[image-{number}.{inline.group(2)}]</em>'

    def listing(match):
        # The editor writes bullet lists as <ol> too
        tag = 'ul' if 'data-list="bullet"' in match.group(1) else 'ol'
        return f'<{tag} style="margin:0;padding-left:24px;">{match.group(1)}</{tag}>'

    result = re.sub(r'<img\b[^>]*>', image, str(core.clean_html(body)))
    result = re.sub(r'(?s)<ol>(.*?)</ol>', listing, result)
    # Without a size of their own, headings are shown far larger than the text
    result = re.sub(r'<(h[1-6])\b[^>]*>',
                    r'<\1 style="margin:12px 0 4px;font-size:16px;line-height:1.4;">', result)
    result = result.replace('<p>', '<p style="margin:0;">')
    result = result.replace('<blockquote>', '<blockquote style="margin:0;padding-left:12px;'
                                            'border-left:3px solid #c8d0de;">')
    return Markup(result)


def _compose_mail(ticket, intro, url, button, status=False, message=None,
                  message_html=None, note=None, details=(), greeting=None,
                  message_label=None, internal=False, image_text=None):
    """(text, HTML) of a mail; call within the recipient's locale. ``ticket`` may
    be None, ``details`` are further (label, value) lines. ``message`` is the plain
    text of an answer, ``message_html`` its formatted form. ``internal`` marks a
    message the customer must not see."""
    status_text = core.status_label(ticket.status) if ticket and status else None
    message_label = message_label or _('Message from support:')
    ticket_label = _('Ticket ID')
    lines = []
    if ticket:
        subject_label, status_name = _('Subject'), _('Status')
        lines += [f'{subject_label}: {ticket.subject}', f'{ticket_label}: #{ticket.id}']
        if status_text:
            lines.append(f'{status_name}: {status_text}')
    lines += [f'{label}: {value}' for label, value in details]
    blocks = [greeting, intro, '\n'.join(lines),
              f'{message_label}\n{message}' if message else None,
              note, f'{button}:\n{url}' if url else None]
    shown = None
    if message:
        shown = (_mail_message_html(message_html, image_text) if message_html
                 else Markup('<br>').join(message.split('\n')))
    html_body = app.jinja_env.get_template('mail/layout.html').render(
        app_name=app.config['APP_NAME'], lang=str(get_locale() or 'en'), greeting=greeting,
        intro=intro, subject=ticket.subject if ticket else None, ticket_label=ticket_label,
        ticket_id=ticket.id if ticket else None, status=status_text,
        status_colour=_MAIL_STATUS_COLOURS.get(ticket.status if ticket else None, '#667085'),
        details=details, message=shown, message_label=message_label, internal=internal,
        note=note, url=url,
        button=button)
    return '\n\n'.join(block for block in blocks if block), html_body


def _staff_locale():
    """Mails to employees are written in the default language of the installation."""
    return force_locale(app.config.get('BABEL_DEFAULT_LOCALE') or 'en')


def _ticket_subject(ticket):
    """The subject of every mail about a ticket, the same whatever happened, so
    that mail programs keep the thread together. Answers are matched by the number
    and either the mail headers or the title after it (``_tagged_ticket``)."""
    project = f' ({ticket.group.name})' if ticket.group else ''
    return f"#{ticket.id} {ticket.subject}{project}"


def _ticket_mail(ticket, intro, status=False, details=(), content=None):
    """Subject and bodies of a mail about a ticket to employees; ``intro`` and
    the labels of ``details`` are translated by the caller.
    ``content`` is the ticket (for its description) or a message whose text goes
    into the mail. Files are not attached."""
    extra = {}
    if content is not None:
        image_text = _('Image')
        body = re.sub(r'<img\b[^>]*>', f'[{image_text}]', content.body or '')
        internal = False
        if isinstance(content, Ticket):
            label = _('Description:')
            files = Attachment.query.filter_by(ticket_id=content.id, message_id=None).count()
        else:
            files = content.attachments.count()
            if content.is_customer_reply:
                label = _('Message from the customer:')
            elif content.is_customer_visible:
                label = _('Message to the customer:')
            else:
                label, internal = _('Internal note \u2013 not for the customer:'), True
        note = (_('Attachments and images are not sent by e-mail. You can see them in the ticket.')
                if files or '<img' in (content.body or '') else None)
        extra = {'message': core._html_to_text(body).replace('\xa0', ' '),
                 'message_html': content.body, 'message_label': label,
                 'internal': internal, 'image_text': image_text, 'note': note}
    text, html_body = _compose_mail(
        ticket, intro, core.external_url('ticket_detail', ticket_id=ticket.id), _('View ticket'),
        status=status, details=details, **extra)
    return {'subject': _ticket_subject(ticket), 'body_text': text,
            'body_html': html_body}


def _watcher_mail(ticket, event, message=None):
    """The arguments of ``notify_watchers`` for employees; ``event`` is
    'reply', 'message' or 'status', ``message`` the new one."""
    with _staff_locale():
        if event == 'reply':
            intro = _('The customer has replied to a ticket you are watching.')
        elif event == 'message':
            intro = _('A new message was added to a ticket you are watching.')
        else:
            intro = _('The status of a ticket you are watching has changed.')
        mail_ = _ticket_mail(ticket, intro, status=event == 'status', content=message)
    return {'subject': mail_['subject'], 'body': mail_['body_text'],
            'body_html': mail_['body_html']}


# Lets the self-tests decide for their own thread, whatever is configured
_customer_auto_mails_override = ContextVar('customer_auto_mails', default=None)


def _customer_auto_mails():
    override = _customer_auto_mails_override.get()
    return app.config['CUSTOMER_AUTO_MAILS'] if override is None else override


def _wants_auto_mail(address):
    """Whether confirmations and status mails go to this submitter. Employees
    get them even while CUSTOMER_AUTO_MAILS is off."""
    return bool(_customer_auto_mails() or inbound._mail_employee(address.strip().lower()))


def _can_view_online(address):
    """Whether the status page is of any use to this recipient: it is public, or
    they have an account to log in with."""
    if app.config['PUBLIC_TICKETS']:
        return True
    address = address.strip().lower()
    customer = _customer_by_email(address)
    return bool(inbound._mail_employee(address) or (customer and customer.is_active))


def _reply_hint():
    """Invites to answer by mail, if answers to our mails are read."""
    read = [app.config.get(key) or '' for key in ('GRAPH_MAILBOX', 'IMAP_USER')]
    read += (app.config.get('MAIL_OWN_ADDRESSES') or '').split(',')
    sender = mail_sender()[1].lower()
    if sender and sender in (email.utils.parseaddr(v)[1].strip().lower() for v in read):
        return _('You can answer by replying to this e-mail. Please keep the subject unchanged.')
    return None


def _kept_from(ticket, address):
    """Whether ``address`` must hear nothing about this internal ticket."""
    return ticket.is_internal and not inbound._mail_employee((address or '').strip().lower())


def notify_submitter_confirmation(ticket, opened_for_them=False):
    if _kept_from(ticket, ticket.submitter_email):
        return
    if not _wants_auto_mail(ticket.submitter_email):
        app.logger.info(f'No confirmation for ticket #{ticket.id}: CUSTOMER_AUTO_MAILS is off')
        return
    if _over_sender_limit(ticket):
        app.logger.warning(f'No confirmation for ticket #{ticket.id}: too many tickets '
                           f'from {ticket.submitter_email} within an hour')
        return
    status_url = core.external_url('ticket_status', token=ticket.token)
    locale = getattr(ticket, 'locale', None) or 'en'
    with force_locale(locale):
        online = _can_view_online(ticket.submitter_email)
        notes = [_("We'll keep you updated by email."), None if online else _reply_hint()]
        text, html_body = _compose_mail(
            ticket, _('We have opened a support ticket for you.') if opened_for_them
            else _('Thank you for submitting your support request.'),
            status_url if online else None, _('View ticket status'),
            note=' '.join(filter(None, notes)))
        send_email(
            subject=_ticket_subject(ticket), ticket=ticket,
            recipients=[ticket.submitter_email],
            body_text=text,
            body_html=html_body,
        )


@app.template_global()
def submitter_gets_status_mail(ticket):
    """Whether changing the status sends the submitter a mail, so that the
    question before it can tell."""
    return not _kept_from(ticket, ticket.submitter_email) and _wants_auto_mail(ticket.submitter_email)


@app.template_global()
def status_mail_choice(ticket):
    """How the question before a status change offers the mail to the submitter:
    '1' ticked, '0' unticked, None if nothing can be chosen (internal ticket)."""
    if _kept_from(ticket, ticket.submitter_email):
        return None
    return '1' if _wants_auto_mail(ticket.submitter_email) else '0'


app.add_template_global(_customer_auto_mails, 'customer_auto_mails')


def notify_submitter_update(ticket, extra_message=None, files=None, author=None,
                            extra_html=None):
    if _kept_from(ticket, ticket.submitter_email):
        return
    # Without an author nobody has written anything: a mere status mail
    # (submitter_gets_status_mail says the same beforehand)
    if not author and not _wants_auto_mail(ticket.submitter_email):
        app.logger.info(f'No status mail for ticket #{ticket.id}: CUSTOMER_AUTO_MAILS is off')
        return
    status_url = core.external_url('ticket_status', token=ticket.token)
    locale = getattr(ticket, 'locale', None) or 'en'
    with force_locale(locale):
        online = _can_view_online(ticket.submitter_email)
        notes, url = [], status_url if online else None
        if files and files.skipped:
            notes.append(_('Some attachments were too large to send by email. You can view them online.')
                         if online else _('Some attachments were too large to send by email.'))
        if ticket.status in ('resolved', 'closed'):
            notes.append(_('This ticket is now closed. No further action is required on your part.'))
            if not (files and files.skipped):
                url = None
        elif not online:
            notes.append(_reply_hint())
        text, html_body = _compose_mail(
            ticket, _('Your support ticket has been updated.'), url, _('View your ticket'),
            status=True, message=extra_message, message_html=extra_html, note=' '.join(filter(None, notes)) or None)
        send_email(
            subject=_ticket_subject(ticket), ticket=ticket,
            recipients=[ticket.submitter_email],
            body_text=text,
            body_html=html_body,
            files=files,
            author=author,
            sent_copy=bool(author),     # an employee's answer, not a mere status mail
        )


def _customer_by_email(address):
    """The customer with this address, be it the main or a further one."""
    address = (address or '').strip().lower()
    customer = Customer.query.filter(db.func.lower(Customer.email) == address).first()
    if customer:
        return customer
    row = CustomerEmail.query.filter_by(email=address).first()
    return row.customer if row else None


def _addresses_of(address):
    """All addresses of the person who uses ``address``, in lower case."""
    customer = _customer_by_email(address)
    return set(customer.all_emails) if customer else {(address or '').strip().lower()}


def _same_person(first, second):
    return (second or '').strip().lower() in _addresses_of(first)


def _customer_map(addresses):
    """{address: customer} for those of the lower-case ``addresses`` which are
    known; further addresses count like the main one."""
    addresses = list(addresses)
    if not addresses:
        return {}
    found = {row.email: row.customer for row in
             CustomerEmail.query.filter(CustomerEmail.email.in_(addresses))}
    found.update({c.email.lower(): c for c in
                  Customer.query.filter(db.func.lower(Customer.email).in_(addresses))})
    return found


def _customer_events(ticket_ids):
    """The latest activity on these tickets which their customer may know of:
    nothing about internal notes."""
    return (TicketEvent.query
            .filter(
                TicketEvent.ticket_id.in_(ticket_ids),
                TicketEvent.event_type.in_(['status', 'customer_reply', 'attachment', 'assignment',
                                            'group', 'ticket_created', 'message_added',
                                            'email_received', 'rating']),
                db.or_(TicketEvent.event_type != 'message_added',
                       db.func.coalesce(TicketEvent.to_value, '') != 'internal'))
            .order_by(TicketEvent.created_at.desc())
            .limit(15).all())


@app.template_global()
def customers_with_sight(ticket):
    """Who outside the staff can see this ticket, in words."""
    found = []
    submitter = ticket.submitter_email.strip().lower()
    if not inbound._mail_employee(submitter) and submitter != 'mantis-import@taskify.local':
        found.append(sender_name(ticket.submitter_email))
    found += [w.customer.name for w in ticket.watches
              if w.customer and w.customer.name not in found]
    if ticket.group and ticket.group.shared_tickets:
        found.append(_('all customers of %(project)s', project=ticket.group.name))
    return found


@app.template_global()
def feed_day(when):
    """The heading of a day in the activity feed (stored times are UTC)."""
    age = (datetime.utcnow().date() - when.date()).days
    if age == 0:
        return _('Today')
    return _('Yesterday') if age == 1 else when.strftime('%d.%m.%Y')


@app.template_global()
def sender_name(address):
    """The name of the customer with this address, else the address."""
    customer = _customer_by_email(address)
    return customer.name if customer else address


def notify_submitter_of_reply(ticket, message, skip=()):
    """Send the submitter a reply which somebody else wrote on their ticket,
    unless they are in ``skip``: they got it by mail already."""
    submitter = ticket.submitter_email.strip().lower()
    author = message.sender_email
    if not author or _kept_from(ticket, submitter) or _same_person(submitter, author) \
            or _addresses_of(submitter) & {a.lower() for a in skip}:
        return
    files = _message_mail_files(message)
    with force_locale(ticket.locale or 'en'):
        online = _can_view_online(submitter)
        notes = [None if online else _reply_hint()]
        if files.skipped:
            notes.append(_('Some attachments were too large to send by email.'))
        text, html_body = _compose_mail(
            ticket, _('Your support ticket has been updated.'),
            core.external_url('ticket_status', token=ticket.token) if online else None,
            _('View your ticket'), message=core._html_to_text(message.body).replace('\xa0', ' '),
            message_html=message.body, note=' '.join(filter(None, notes)) or None,
            message_label=_('Message from %(name)s:', name=sender_name(author)))
        send_email(
            subject=_ticket_subject(ticket), ticket=ticket,
            recipients=[ticket.submitter_email], body_text=text, body_html=html_body,
            files=files, silent=True)


def notify_assignee_customer_reply(ticket, message=None):
    if ticket.assignee:
        recipients = [ticket.assignee.email]
    else:
        responsible = ticket.group.responsible_employees if ticket.group else []
        recipients = ([e.email for e in responsible if e.is_active]
                      or [e.email for e in Employee.query.filter_by(is_active=True).all()])
    if recipients:
        with _staff_locale():
            content = _ticket_mail(
                ticket,
                _('The customer has replied to a ticket.'),
                details=[(_('From'), ticket.submitter_email)], content=message)
        # customer is the actor here — don't flash employee emails to them
        send_email(recipients=recipients, silent=True, ticket=ticket, **content)
    return recipients


def notify_responsible_new_ticket(ticket, exclude_employee_id=None, everybody=True):
    """Tell the project's responsible employees about a ticket nobody works on yet.

    Without a project, or without anybody responsible for it, all active
    employees are told, unless ``everybody=False``. Returns the addresses.
    """
    if ticket.assignee or ticket.status not in ('open', 'in_progress'):
        return []
    group = ticket.group
    found = [e for e in group.responsible_employees if e.is_active] if group else []
    fallback = not found
    if fallback:
        # The limit keeps a flood of tickets from reaching every mailbox
        if not everybody or (not inbound._mail_employee(ticket.submitter_email.strip().lower())
                             and _over_sender_limit(ticket)):
            return []
        found = Employee.query.filter_by(is_active=True).all()
    submitter = ticket.submitter_email.lower()
    recipients = [e.email for e in found
                  if e.id != exclude_employee_id and e.email.lower() != submitter]
    if not recipients:
        return []
    with _staff_locale():
        if not fallback:
            intro = _('There is a new unassigned ticket in a project you are responsible for.')
        elif group:
            intro = _('There is a new ticket in a project nobody is responsible for.')
        else:
            intro = _('There is a new ticket without a project.')
        content = _ticket_mail(
            ticket, intro,
            details=[(_('Project'), group.name if group else '-'),
                     (_('Submitted by'), ticket.submitter_email)],
            content=ticket)
    for address in recipients:
        send_email(recipients=[address], silent=True, ticket=ticket, **content)
    return recipients


def notify_new_ticket_addresses(ticket, skip=()):
    """Tell the NEW_TICKET_NOTIFY addresses about a ticket from the web form,
    except those in ``skip``, who got a mail about it already."""
    told = {address.lower() for address in skip}
    recipients = [a for a in core.new_ticket_addresses() if a not in told]
    if not recipients:
        return
    with _staff_locale():
        content = _ticket_mail(
            ticket,
            _('A new ticket has been created.'),
            details=[(_('Project'), ticket.group.name if ticket.group else '-'),
                     (_('Submitted by'), ticket.submitter_email)],
            content=ticket)
    for address in recipients:
        send_email(recipients=[address], silent=True, allow_own=True, ticket=ticket,
                   headers={core._NOTICE_HEADER: 'new-ticket'}, **content)


def notify_assignee_assigned(ticket, employee):
    with _staff_locale():
        content = _ticket_mail(
            ticket,
            _('You have been assigned to a support ticket.'), status=True,
            details=[(_('Submitted by'), ticket.submitter_email)])
    send_email(recipients=[employee.email], ticket=ticket, **content)


def notify_watchers(ticket, subject, body, exclude_employee_id=None, silent=False,
                    customer_extra_message=None, notify_customers=True, files=None,
                    author=None, customer_extra_html=None, body_html=None, skip=(),
                    from_customer=False, notify_employees=True):
    """Notify all watchers of a ticket update.

    Employee watchers receive the internal ``subject``/``body`` email.
    Customer watchers receive a customer-friendly localized email (like
    notify_submitter_update) unless ``notify_customers=False`` (used for
    internal-only messages that customers should not see). A visible message
    reaches them in any case, a mere status change only with automatic mails on;
    ``from_customer`` says that a customer wrote the message.
    The ticket submitter is skipped for customer watcher emails because they
    already receive their own notification via notify_submitter_update.
    ``skip`` are addresses which got a mail about this already, or wrote it.
    """
    assignee_id = ticket.assignment.employee_id if ticket.assignment else None
    # Exclude the submitter employee if the ticket was submitted by a staff member
    submitter_emp = Employee.query.filter(Employee.email.ilike(ticket.submitter_email)).first()
    excluded_emp = {eid for eid in [exclude_employee_id, assignee_id,
                                    submitter_emp.id if submitter_emp else None] if eid}
    # Exclude the submitter from customer-watcher emails (they get a direct notification)
    submitter_cust = _customer_by_email(ticket.submitter_email)
    excluded_cust = {submitter_cust.id} if submitter_cust else set()

    notify_customers = notify_customers and not ticket.is_internal
    watches = TicketWatch.query.filter_by(ticket_id=ticket.id).all()
    notified = []
    skipped = {address.strip().lower() for address in skip}
    for w in watches:
        if w.employee_id is not None:
            if notify_employees and w.employee_id not in excluded_emp and w.employee.is_active \
                    and w.employee.email.lower() not in skipped:
                send_email(subject=subject, ticket=ticket, recipients=[w.employee.email], body_text=body,
                           body_html=body_html, silent=True)
                notified.append(w.employee.username)
        elif notify_customers and (author or customer_extra_message or _customer_auto_mails()) \
                and w.customer_id is not None \
                and w.customer_id not in excluded_cust and w.customer.is_active \
                and core._customer_may_access(w.customer, ticket) \
                and not skipped.intersection(w.customer.all_emails):
            ticket_url = core.external_url('ticket_status', token=ticket.token)
            locale = getattr(ticket, 'locale', None) or 'en'
            with force_locale(locale):
                notes = [_('Some attachments were too large to send by email. You can view them online.')
                         if files and files.skipped else None,
                         _('You receive this e-mail because you watch this ticket. You can stop '
                           'watching on the ticket page.'),
                         _reply_hint()]
                cust_body, cust_html = _compose_mail(
                    ticket, _('A ticket you are watching has been updated.'), ticket_url,
                    _('View ticket'), status=True, message=customer_extra_message,
                    message_html=customer_extra_html, note=' '.join(filter(None, notes)),
                    message_label=_('Message from the customer:') if from_customer else None)
            send_email(
                subject=_ticket_subject(ticket), ticket=ticket,
                recipients=[w.customer.email],
                body_text=cust_body,
                body_html=cust_html,
                silent=True,
                files=files,
                author=author,
            )
            notified.append(w.customer.name)
    if notified and not silent:
        flash(_('Watcher notification sent to: %(names)s.',
                names=', '.join(notified)), 'info')


def notify_mentions(ticket, mentioned_usernames, sender_id, message=None):
    """Add each @mentioned active employee as a watcher and email them.

    Unlike the general watcher notification, the mention email is sent even if
    the employee is already a watcher or the assignee — they are being directly
    addressed. The sender themselves is the only person skipped.
    """
    if not mentioned_usernames:
        return
    with _staff_locale():
        content = _ticket_mail(
            ticket,
            _('You were mentioned in a message.'), content=message)
    for username in set(mentioned_usernames):
        emp = Employee.query.filter_by(username=username, is_active=True).first()
        if emp is None or emp.id == sender_id:
            continue
        # Add as watcher if not already watching
        if not TicketWatch.query.filter_by(ticket_id=ticket.id, employee_id=emp.id).first():
            db.session.add(TicketWatch(ticket_id=ticket.id, employee_id=emp.id))
            db.session.commit()
        send_email(recipients=[emp.email], silent=True, ticket=ticket, **content)



def _make_setup_token(user):
    """Generate a 72-hour password-setup token, persist it, and return it."""
    token = secrets.token_urlsafe(32)
    user.setup_token = token
    user.setup_token_expires = datetime.utcnow() + timedelta(hours=72)
    db.session.commit()
    return token


def _invite_token(customer):
    """A password token for a customer who is about to get it by mail."""
    customer.invited_at = datetime.utcnow()
    return _make_setup_token(customer)


def _invitation_failed(customer):
    customer.invited_at = customer.setup_token = customer.setup_token_expires = None
    db.session.commit()


def _mail_invitation(customer, url):
    """Send the password link; a mail which fails leaves them not invited."""
    sent = send_setup_email(customer.email, customer.name, url)
    if not sent and not (app.config.get('MAIL_SUPPRESS_SEND') or app.config.get('TESTING')):
        _invitation_failed(customer)


def send_setup_email(user_email, user_name, setup_url):
    app_name = app.config['APP_NAME']
    with _staff_locale():
        title = _('Set up your password')
        text, html_body = _compose_mail(
            None, _('An account has been created for you on %(app)s.', app=app_name),
            setup_url, _('Set password'), greeting=_('Hello %(name)s,', name=user_name),
            note=_('The link is valid for 72 hours. If you did not expect this email, '
                   'you can ignore it.'))
    return send_email(subject=f'{app_name} \u2013 {title}', recipients=[user_email],
                      body_text=text, body_html=html_body)


def _send_invitations(invites, base_url):
    """Mail the password links of ``invites``, (customer id, token) pairs, one
    after the other."""
    suppressed = app.config.get('MAIL_SUPPRESS_SEND') or app.config.get('TESTING')
    with app.test_request_context(base_url=base_url):
        for number, (customer_id, token) in enumerate(invites):
            customer = db.session.get(Customer, customer_id)
            if not customer or customer.setup_token != token:
                continue
            if number and not suppressed:
                time.sleep(2)   # mail servers limit how fast one may send
            _mail_invitation(customer, core.external_url('setup_password', token=token))
