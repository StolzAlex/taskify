"""Incoming e-mail by IMAP or Microsoft Graph, and its commands."""
import email as _email_lib
import base64
import hashlib
import html
import imaplib
import os
import click
import re
import time
import uuid
from datetime import datetime, timedelta
from email.header import decode_header as _decode_header
import requests as http_requests
import mimetypes
from markupsafe import escape
from werkzeug.utils import secure_filename
from sqlalchemy.orm.attributes import flag_modified
from models import db, Employee, Customer, CustomerEmail, Ticket, Message, Attachment, TicketEvent, TicketWatch, InlineImage, InboundMail, MailDomain
import app as core
from app import app
import ai
import mails


# ---------------------------------------------------------------------------
# Inbound e-mail – IMAP polling
# ---------------------------------------------------------------------------

def _decode_mime_words(value):
    """Decode a MIME encoded-word header value to a plain Unicode string."""
    if not value:
        return ''
    result = ''
    for part, enc in _decode_header(value):
        if isinstance(part, bytes):
            result += part.decode(enc or 'utf-8', errors='replace')
        else:
            result += part
    return result.strip()


def _mail_html_to_text(source):
    """Readable plain text from an HTML mail, keeping its line breaks.

    The result is untrusted text: escape it before showing it.
    """
    text = re.sub(r'(?is)<(style|script|head)\b.*?</\1\s*>', ' ', source)
    text = re.sub(r'\s+', ' ', text)   # line breaks in the source mean nothing
    text = re.sub(r'(?i)<br\s*/?>|</(?:div|tr|li|h[1-6])\s*>', '\n', text)
    text = re.sub(r'(?i)</(?:p|table|ul|ol|blockquote)\s*>', '\n\n', text)
    text = html.unescape(re.sub(r'<[^>]+>', '', text)).replace('\xa0', ' ')
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r' ?\n ?', '\n', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


def _linked_image_texts(source):
    """The alternative texts of the images an HTML mail only links to, such as
    the logo of a signature. Embedded images (cid:) are not among them."""
    texts = set()
    for tag in re.findall(r'(?is)<img\b[^>]*>', source):
        attrs = {name.lower(): html.unescape(a or b) for name, a, b in
                 re.findall(r"""([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag)}
        alt = ' '.join(attrs.get('alt', '').split())
        if alt and re.match(r'(?i)\s*(?:https?:)?//', attrs.get('src', '')):
            texts.add(alt)
    return texts


def _drop_image_placeholders(text, source):
    """Remove what stands in the text version of a mail for the linked images of
    its HTML version ``source``: "[Company logo]" or "[image: Company logo]"."""
    for alt in _linked_image_texts(source):
        words = r'\s+'.join(map(re.escape, alt.split()))
        text = re.sub(rf'\[(?:(?:image|Bild):\s*)?{words}\][ \t]*', '', text)
    return text


def _own_parts(msg):
    """The parts of a mail, without those of mails attached to it."""
    if msg.get_content_type() == 'message/rfc822':
        return
    if not msg.is_multipart():
        yield msg
        return
    for part in msg.get_payload():
        yield from _own_parts(part)


def _extract_email_body(msg):
    """Return the text content of an email as safe HTML ready for ticket storage."""
    plain = None
    html_raw = None

    if msg.is_multipart():
        for part in _own_parts(msg):
            ct = part.get_content_type()
            disp = str(part.get('Content-Disposition', ''))
            if 'attachment' in disp:
                continue
            charset = part.get_content_charset() or 'utf-8'
            payload = part.get_payload(decode=True)
            if payload is None:
                continue
            decoded = payload.decode(charset, errors='replace')
            if ct == 'text/plain' and plain is None:
                plain = decoded
            elif ct == 'text/html' and html_raw is None:
                html_raw = decoded
    else:
        charset = msg.get_content_charset() or 'utf-8'
        payload = msg.get_payload(decode=True)
        decoded = payload.decode(charset, errors='replace') if payload else ''
        if msg.get_content_type() == 'text/html':
            html_raw = decoded
        else:
            plain = decoded

    if plain:
        text = _drop_image_placeholders(plain, html_raw or '').strip()
    elif html_raw:
        # Keep the places of embedded images, written like Outlook does in plain text
        marked = re.sub(r"""(?is)<img\b[^>]*?\bsrc\s*=\s*["']cid:([^"']+)["'][^>]*>""",
                        r' [cid:\1] ', html_raw)
        text = _mail_html_to_text(marked)
    else:
        text = ''

    return _text_to_html(text)


def _imap_files(msg):
    """The attached files of a mail, see ``_attach_mail_files``. Attached mails
    are left out."""
    if msg.get_content_type() == 'message/rfc822':
        app.logger.info('[IMAP] Attached mail not imported')
        return []
    if msg.is_multipart():
        return [item for part in msg.get_payload() for item in _imap_files(part)]
    kind = msg.get_content_type()
    disposition = msg.get_content_disposition()
    name = _decode_mime_words(msg.get_filename())
    cid = str(msg.get('Content-ID') or '').strip().strip('<>') or None
    # The text of the mail itself
    if kind in ('text/plain', 'text/html') and disposition != 'attachment' and not name:
        return []
    data = msg.get_payload(decode=True)
    if not data:
        return []
    if not name:
        name = f"{'image' if cid else 'attachment'}{mimetypes.guess_extension(kind) or ''}"
    return [{'name': name, 'type': kind, 'cid': cid,
             'inline': bool(cid) and disposition != 'attachment',
             'data': data if len(data) <= app.config['MAX_CONTENT_LENGTH'] else None}]


# Lines that start the quoted history below a reply
_QUOTE_START = re.compile(
    r'^(?:'
    r'-{3,}\s*(?:Original Message|Ursprüngliche Nachricht)\s*-{3,}'
    r'|_{10,}'
    r'|On\b[^\n]{0,200}(?:\n[^\n]{0,200})?\bwrote:'
    r'|Am\b[^\n]{0,200}(?:\n[^\n]{0,200})?\bschrieb\b[^\n]{0,200}:'
    r'|(?:From|Von):[^\n]*\n(?:[^\n]*\n){0,2}?(?:Sent|Gesendet|Date|Datum):'
    r')\s*',
    re.MULTILINE | re.IGNORECASE)


def _strip_quoted_text(text):
    """Cut the quoted history off a reply; keep everything if nothing else is left."""
    text = text.replace('\r\n', '\n').strip()
    match = _QUOTE_START.search(text)
    new = text[:match.start()] if match else text
    lines = new.rstrip().split('\n')
    while lines and (not lines[-1].strip() or lines[-1].lstrip().startswith('>')):
        lines.pop()
    return '\n'.join(lines).strip() or text


# What Outlook adds after phone numbers and addresses in the text of a mail
_LINK_SUFFIX_RE = re.compile(r'<(?:mailto|tel):[^<>\n]*>', re.IGNORECASE)
_STORED_LINK_SUFFIX_RE = re.compile(r'&lt;(?:mailto|tel):(?:(?!&[lg]t;)[^<>\r\n])*&gt;',
                                    re.IGNORECASE)


def _tidy_lines(text):
    """Unix line breaks, no trailing blanks, never more than one empty line in a
    row (Outlook produces long runs of them) and no ``<tel:…>`` / ``<mailto:…>``."""
    text = _LINK_SUFFIX_RE.sub('', text.replace('\r\n', '\n').replace('\r', '\n'))
    text = re.sub(r'[ \t\xa0\u200b]+(?=\n)', '', text)
    return re.sub(r'\n{3,}', '\n\n', text).strip()


# Paragraphs are shown without a gap, as in the editor; an empty line is stored
# the way the editor stores it
_EMPTY_LINE = '<p><br></p>'
# The end of a filled paragraph that another filled element follows directly
_PARAGRAPH_GAP = re.compile(r'(?<!<p><br>)</p>(\n?)(?=<(?!p><br></p>)[a-z])')


def _add_empty_lines(body):
    """Put an empty line after every paragraph of an imported text. Changes
    nothing if applied again."""
    return _PARAGRAPH_GAP.sub(lambda m: f'</p>{m[1]}{_EMPTY_LINE}{m[1]}', body or '')


def _paragraphs_to_html(text):
    """HTML of tidied and escaped text: empty lines separate paragraphs."""
    return _add_empty_lines('<p>' + text.replace('\n\n', '</p><p>').replace('\n', '<br>') + '</p>')


def _text_to_html(text):
    text = _tidy_lines(text)
    if not text:
        return '<p>(Empty message)</p>'
    return _paragraphs_to_html(str(escape(text)))


def _html_body_to_text(body_html):
    """Plain text with line breaks from the HTML produced for a mailed-in ticket."""
    text = body_html.replace(_EMPTY_LINE, '')   # the paragraph end already makes one
    text = re.sub(r'(?i)<br\s*/?>', '\n', text)
    text = re.sub(r'(?i)</p>', '\n\n', text)
    return html.unescape(re.sub(r'<[^>]+>', '', text)).strip()


def _referenced_ticket(subject, headers):
    """The ticket named in the subject whose mails this one answers according to
    its headers, or None. Holds also after the title has been changed."""
    references = ' '.join(str(value) for name, value in headers
                          if name.lower() in ('in-reply-to', 'references'))
    for number in re.findall(r'#(\d{1,9})\b', subject):
        ticket = db.session.get(Ticket, int(number))
        if ticket and f'<{mails.thread_key(ticket)}@' in references:
            return ticket
    return None


def _tagged_ticket(subject, headers=()):
    """The ticket an answer to one of our mails belongs to, or None."""
    referenced = _referenced_ticket(subject or '', headers)
    if referenced:
        return referenced
    tag = re.escape(f"[{app.config['APP_NAME']}]")
    subject = ' '.join((subject or '').split())
    # "#12 Title (Project)", also after "Re:" and the like. Without a tag of our
    # own the title has to fit too: others number their mails as well.
    for found in re.finditer(r'(?:^|[:\]] ?)#(\d{1,9}) ', subject):
        ticket = db.session.get(Ticket, int(found.group(1)))
        if ticket:
            title = ' '.join(ticket.subject.split())
            rest = subject[found.end():]
            if rest == title or rest.startswith(title + ' ('):
                return ticket
    # Earlier mails: "[App] Title (Project #12)"
    last = re.search(tag + r' .*#(\d{1,9})\)$', subject, re.IGNORECASE)
    # "[App] ... #12: Title", the form of earlier mails
    first = re.search(tag + r'[^#]{0,80}#(\d{1,9})\b', subject, re.IGNORECASE)
    if first:
        ticket = db.session.get(Ticket, int(first.group(1)))
        # both fit where a title holds such a number: an earlier mail ends with
        # the title of the ticket it names first
        if ticket and (not last or subject.endswith(' '.join(ticket.subject.split()))):
            return ticket
    return db.session.get(Ticket, int(last.group(1))) if last else None


def _staff_replied_ticket(from_addr, subject, headers=()):
    """The ticket whose notification an employee answers. Closed tickets count
    too: the mail of an employee does not reopen them."""
    return _tagged_ticket(subject, headers) if _mail_employee(from_addr) else None


def _watcher_replied_ticket(from_addr, subject, headers=()):
    """The open ticket whose notification a watching customer answers."""
    ticket = _tagged_ticket(subject, headers)
    if not ticket or ticket.status == 'closed':
        return None
    customer = mails._customer_by_email(from_addr)
    watching = customer and customer.is_active and TicketWatch.query.filter_by(
        ticket_id=ticket.id, customer_id=customer.id).first()
    # the watch of a contact who may not see the ticket counts for nothing
    return ticket if watching and core._customer_may_access(customer, ticket) else None


def _replied_ticket(from_addr, subject, headers=()):
    """The ticket a mail answers, or None if it has to become a new ticket.

    Subject or headers must show one of our mails (``_tagged_ticket``), and the sender
    the person who submitted that ticket: a number alone proves nothing.
    """
    ticket = _tagged_ticket(subject, headers)
    if not ticket or not mails._same_person(ticket.submitter_email, from_addr):
        return None
    # A closed ticket stays closed; the mail starts a new one
    return None if ticket.status == 'closed' else ticket


def _is_automatic_mail(headers):
    """True for out-of-office notices, bounces and other machine-generated mail."""
    values = {name.lower(): str(value).strip().lower() for name, value in headers}
    return (values.get('auto-submitted', 'no').split(';')[0].strip() != 'no'
            or values.get('precedence') in ('bulk', 'junk', 'auto_reply')
            or 'x-autoreply' in values or 'x-autorespond' in values
            or 'x-taskify-mail' in values
            or values.get('return-path') == '<>'
            or 'report-type=delivery-status' in values.get('content-type', ''))


def _ignore_reason(from_addr, headers):
    """Why an incoming mail must neither open nor answer a ticket, or None."""
    if not from_addr or '@' not in from_addr:
        return 'no sender address'
    if core._is_own_address(from_addr):
        return 'sent from our own address'
    if from_addr.split('@')[0] in ('mailer-daemon', 'postmaster'):
        return 'delivery report'
    if _is_automatic_mail(headers):
        return 'automatic mail'
    return None


def _add_inbound_reply(ticket, body_html, received=None, sender=None):
    """Attach a mailed-in reply to its ticket (the caller commits)."""
    message = Message(ticket_id=ticket.id, employee_id=None, body=body_html,
                      is_customer_visible=False, is_customer_reply=True, sender_email=sender,
                      created_at=received or datetime.utcnow())
    db.session.add(message)
    if ticket.status == 'resolved':
        core.log_event(ticket, 'status', from_value='resolved', to_value='open')
        ticket.status = 'open'
    ticket.updated_at = max(filter(None, (ticket.updated_at, received or datetime.utcnow())))
    core.log_event(ticket, 'customer_reply')
    return message


def _customer_copy(message):
    """The arguments of ``notify_watchers`` which send watching customers the
    text and files of a message they may see."""
    return {'customer_extra_message': core._html_to_text(message.body).replace('\xa0', ' '),
            'customer_extra_html': message.body, 'files': mails._message_mail_files(message),
            'from_customer': bool(message.is_customer_reply)}


def _notify_mail_answer(ticket, message, addressed=()):
    """Pass an answer to the customer, written in a mail program, on to the
    watching customers. ``addressed`` got the mail itself. Employees are not told."""
    base_url = app.config.get('APP_BASE_URL') or 'http://localhost:5000'
    with app.test_request_context(base_url=base_url):
        mails.notify_watchers(ticket, '', '', silent=True, notify_employees=False,
                        skip=addressed, **_customer_copy(message))


def _notify_inbound_reply(ticket, message, addressed=()):
    """Notify staff and watching customers of a mailed-in reply, like a portal
    reply. ``addressed`` wrote or got the mail already."""
    base_url = app.config.get('APP_BASE_URL') or 'http://localhost:5000'
    with app.test_request_context(base_url=base_url):
        told = mails.notify_assignee_customer_reply(ticket, message)
        mails.notify_watchers(
            ticket,
            **mails._watcher_mail(ticket, 'reply', message),
            silent=True,
            skip=[*(told or []), *addressed],
            **_customer_copy(message),
        )
        mails.notify_submitter_of_reply(ticket, message, skip=addressed)


def _inbound_key(*parts):
    """Identifies one incoming mail across polls."""
    joined = '\0'.join(str(p or '') for p in parts)
    return hashlib.sha256(joined.encode('utf-8', 'surrogateescape')).hexdigest()


def _inbound_done(key):
    record = db.session.get(InboundMail, key)
    return bool(record and record.processed_at)


def _sender_allowlist():
    """Test whether an address may open a ticket while only customers may do so:
    an active customer account, or a listed domain. A deactivated account stays
    blocked even if its domain is listed."""
    accounts = {address.strip().lower(): active for address, active in
                db.session.query(Customer.email, Customer.is_active)}
    for address, active in db.session.query(CustomerEmail.email, Customer.is_active).join(
            Customer, Customer.id == CustomerEmail.customer_id):
        accounts[address] = active
    domains = {row.domain for row in MailDomain.query}

    def allowed(address):
        if address in accounts:
            return accounts[address]
        return address.rpartition('@')[2] in domains
    return allowed


def _normalize_domain(value):
    """``example.com`` from "@Example.com"; None if it is no mail domain."""
    domain = (value or '').strip().lower().removeprefix('@').rstrip('.')
    try:
        domain = domain.encode('idna').decode('ascii')
    except UnicodeError:
        return None
    label = r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
    return domain if re.fullmatch(rf'(?:{label}\.)+{label}', domain) else None


def _mail_employee(address):
    return Employee.query.filter(db.func.lower(Employee.email) == address,
                                 Employee.is_active.is_(True)).first()


def _may_join_thread(from_addr, ticket, allowed=None):
    """Whether a mail of the ticket's thread belongs into it: from the submitter,
    from staff, or from a colleague of the submitter (same domain) who passes
    ``allowed``, if given."""
    submitter = ticket.submitter_email.strip().lower()
    if mails._same_person(submitter, from_addr) or _mail_employee(from_addr):
        return True
    return (from_addr.rpartition('@')[2] == submitter.rpartition('@')[2]
            and (allowed is None or allowed(from_addr)))


def _conversation_ticket(from_addr, conversation, allowed=None):
    """The open ticket an earlier mail of the same thread went into."""
    if not conversation:
        return None
    records = InboundMail.query.filter(
        InboundMail.conversation == conversation,
        InboundMail.ticket_id.isnot(None)).order_by(InboundMail.processed_at.desc())
    for record in records:
        ticket = db.session.get(Ticket, record.ticket_id)
        if (ticket and ticket.status != 'closed'
                and _may_join_thread(from_addr, ticket, allowed)):
            return ticket
    return None


def _add_thread_mail(ticket, from_addr, body_html, received=None, recipients=()):
    """Add a mail to its ticket (the caller commits) and return the message.
    A mail from staff is an answer visible to the customer if the submitter is
    among ``recipients``, else an internal note; any other is a customer reply.
    Pass ``recipients`` only for mails whose sender is proven: the sender of a
    mail can be forged."""
    if from_addr != ticket.submitter_email.strip().lower():
        body_html = f'<p><em>E-Mail von {escape(from_addr)}</em></p>{_EMPTY_LINE}' + body_html
        employee = _mail_employee(from_addr)
        if employee:
            when = received or datetime.utcnow()
            visible = bool(mails._addresses_of(ticket.submitter_email) & set(recipients))
            note = Message(ticket_id=ticket.id, employee_id=employee.id, body=body_html,
                           is_customer_visible=visible, is_customer_reply=False,
                           created_at=when)
            db.session.add(note)
            ticket.updated_at = max(filter(None, (ticket.updated_at, when)))
            return note
    return _add_inbound_reply(ticket, body_html, received, from_addr)


_MAIL_IMAGE_TYPES = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/gif': 'gif',
                     'image/webp': 'webp'}


def _attach_mail_files(target, files, full_text, written):
    """Store the files of a mail with ``target``, its ticket or message (flushed,
    not committed). An image is shown where the text refers to it, anything else
    becomes an attachment. Paths of new files are added to ``written``.

    ``files`` are dicts with name, type, cid, inline and data (None: too large).
    """
    is_ticket = isinstance(target, Ticket)
    ticket_id = target.id if is_ticket else target.ticket_id
    folder = os.path.join(app.config['UPLOAD_FOLDER'], str(ticket_id))
    body, skipped = target.body, []

    def write(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        written.append(path)
        with open(path, 'wb') as fh:
            fh.write(data)

    for item in files:
        marker = f"[cid:{escape(item['cid'])}]" if item['cid'] else None
        shown = bool(marker and marker in body)
        # An image of the quoted history that was cut off a reply
        if not shown and item['inline'] and item['cid'] and f"[cid:{item['cid']}]" in full_text:
            continue
        if item['data'] is None:
            skipped.append(item['name'])
            continue
        ext = _MAIL_IMAGE_TYPES.get(item['type'])
        if shown and ext:
            image_id = uuid.uuid4().hex
            write(os.path.join(folder, 'inline', f'{image_id}.{ext}'), item['data'])
            db.session.add(InlineImage(id=image_id, ticket_id=ticket_id, ext=ext))
            body = body.replace(marker, f'<img src="/inline/{image_id}.{ext}" alt="">')
            continue
        name = secure_filename(item['name']) or 'attachment'
        suffix = os.path.splitext(name)[1][:16]
        stored = f'{uuid.uuid4().hex}{suffix}'
        write(os.path.join(folder, stored), item['data'])
        db.session.add(Attachment(
            ticket_id=ticket_id, message_id=None if is_ticket else target.id,
            filename=stored, original_filename=name[-200:], size=len(item['data'])))
    if skipped:
        body += (f"{_EMPTY_LINE}<p><em>Nicht übernommen, zu groß: "
                 f"{escape(', '.join(skipped))}</em></p>")
    target.body = body


def _remove_files(paths):
    for path in paths:
        try:
            os.remove(path)
        except OSError:
            app.logger.warning('Could not remove file: %s', path)


def _default_ticket_locale():
    """Language of a ticket nobody chose one for, such as a mailed-in one."""
    value = app.config.get('BABEL_DEFAULT_LOCALE')
    return value if value in app.config['BABEL_SUPPORTED_LOCALES'] else 'en'


def _ticket_locale(*texts):
    """The language a ticket is written in, else the default one."""
    language = ai._language_of(texts, needed=1)
    if language in app.config['BABEL_SUPPORTED_LOCALES']:
        return language
    return _default_ticket_locale()


def _external_recipients(from_addr, recipients):
    """The recipients of a mail who belong neither to us nor to the sender's
    organisation, in the order To, Cc."""
    ours = {a.rpartition('@')[2] for a in core.own_addresses() | {from_addr}}
    staff = {email_.strip().lower() for email_, in db.session.query(Employee.email)}
    return [a for a in recipients
            if '@' in a and not core._is_own_address(a) and a not in staff
            and a.rpartition('@')[2] not in ours]


def _add_outreach_ticket(employee, customer, subject, body_html, received=None):
    """A ticket for a mail with which an employee approached ``customer``: the
    customer is the submitter, the mail an answer visible to them (the caller
    commits). Returns the ticket and that message."""
    when = received or datetime.utcnow()
    note = f'<p><em>Per E-Mail von {escape(employee.email)} begonnen</em></p>'
    ticket = Ticket(submitter_email=customer, subject=subject[:200], body=note, status='open',
                    locale=_ticket_locale(subject, body_html),
                    created_at=when, updated_at=when)
    db.session.add(ticket)
    db.session.flush()
    message = _add_thread_mail(ticket, employee.email.strip().lower(), body_html, when,
                               [customer])
    db.session.add(TicketEvent(ticket_id=ticket.id, employee_id=employee.id,
                               event_type='message_added', created_at=when))
    return ticket, message


def _store_inbound_mail(key, from_addr, subject, body_html, headers, reply_text='',
                        conversation=None, received=None, notify=True, customers_only=None,
                        load_files=None, full_text='', recipients=(), addressed=()):
    """Turn one incoming mail into a ticket or a reply, exactly once.

    The result and the note that the mail is done are committed together, so a
    mail that stays unread in the mailbox is never processed a second time.
    Returns 'not_customer' for a sender who may not open a ticket; nothing is
    noted then, so the mail can be imported once the customer exists.
    ``received`` dates mails from the past; ``notify=False`` imports silently.
    ``load_files`` returns the files of the mail, see ``_attach_mail_files``.
    ``recipients`` are only passed for mails whose sender is proven. With them,
    a new mail of an employee to an outsider opens the outsider's ticket.
    ``addressed`` are all recipients, proven or not: they need no copy.
    Raises if nothing could be stored.
    """
    if _inbound_done(key):
        return
    reason = _ignore_reason(from_addr, headers)
    if reason:
        app.logger.warning(f'[Mail] Ignored mail from {from_addr or "?"} ({reason}): {subject}')
        return
    if customers_only is None:
        customers_only = app.config['INBOUND_CUSTOMERS_ONLY']
    allowed = _sender_allowlist() if customers_only else None
    replied = (_replied_ticket(from_addr, subject, headers)
               or _conversation_ticket(from_addr, conversation, allowed)
               or _staff_replied_ticket(from_addr, subject, headers)
               or _watcher_replied_ticket(from_addr, subject, headers))
    employee = None if replied or not recipients else _mail_employee(from_addr)
    outsiders = _external_recipients(from_addr, recipients) if employee else []
    # While only customers may have tickets, that applies to the one approached
    customer = next((a for a in outsiders if not allowed or allowed(a)), None)
    if allowed and not replied and (not customer if outsiders else not allowed(from_addr)):
        app.logger.info(f'[Mail] Sender not allowed, left in the mailbox: {from_addr}')
        return 'not_customer'
    files = load_files() if load_files else []
    if replied:
        ticket = replied
        text = _strip_quoted_text(reply_text or _html_body_to_text(body_html))
        target = _add_thread_mail(ticket, from_addr, _text_to_html(text), received,
                                  recipients)
        from_customer = bool(target.is_customer_reply)
    elif customer:
        ticket, target = _add_outreach_ticket(employee, customer, subject, body_html,
                                              received)
    else:
        ticket = Ticket(submitter_email=from_addr, subject=subject[:200], body=body_html,
                        status='open', locale=_ticket_locale(subject, body_html),
                        created_at=received or datetime.utcnow(),
                        updated_at=received or datetime.utcnow())
        db.session.add(ticket)
        db.session.flush()
        core.log_event(ticket, 'email_received')
        target = ticket
    record = db.session.get(InboundMail, key) or InboundMail(key=key)
    record.processed_at = datetime.utcnow()
    record.ticket_id, record.conversation = ticket.id, conversation
    record.files_fetched = load_files is not None
    db.session.add(record)
    written = []
    try:
        if files:
            db.session.flush()
            _attach_mail_files(target, files, full_text, written)
        db.session.commit()
    except Exception:
        db.session.rollback()
        _remove_files(written)
        raise
    app.logger.info(f'[Mail] {"Reply" if replied else "New ticket"} #{ticket.id} from {from_addr}')
    # The mail is stored; a failing notification must not make it count as unprocessed
    try:
        if customer:
            _apply_sender_project(ticket)
            if notify:      # no confirmation: neither of the two asked for a ticket
                with app.test_request_context(
                        base_url=app.config.get('APP_BASE_URL') or 'http://localhost:5000'):
                    mails.notify_responsible_new_ticket(ticket, exclude_employee_id=employee.id,
                                                  everybody=False)
        elif not notify:
            if not replied:
                _apply_sender_project(ticket)
        elif replied:
            had_it = [from_addr, *addressed, *recipients]
            if from_customer:
                _notify_inbound_reply(ticket, target, had_it)
            elif target.is_customer_visible:
                _notify_mail_answer(ticket, target, had_it)
        else:
            _confirm_inbound_ticket(ticket)
    except Exception:
        db.session.rollback()
        app.logger.exception(f'[Mail] Notifications for ticket #{ticket.id} failed')


_INBOUND_MIN_ATTEMPTS = 5
_INBOUND_RETRY_PERIOD = timedelta(hours=24)


def _inbound_failed(key, keep=False):
    """Count a failed attempt. True once the mail has to be left to a person."""
    record = db.session.get(InboundMail, key) or InboundMail(
        key=key, attempts=0, created_at=datetime.utcnow())
    record.attempts += 1
    give_up = (record.attempts >= _INBOUND_MIN_ATTEMPTS
               and datetime.utcnow() - record.created_at >= _INBOUND_RETRY_PERIOD)
    db.session.add(record)
    if give_up and not keep:
        db.session.flush()
        db.session.delete(record)   # marking the mail unread starts over
    db.session.commit()
    return give_up


def _try_inbound(key, label, process, keep=False):
    """Run ``process``; returns its result or 'done', else 'retry' (leave unread)
    or 'give_up'. ``keep`` keeps the failure record of a mail that was given up."""
    try:
        return process() or 'done'
    except Exception:
        db.session.rollback()
        app.logger.exception(f'{label} Processing failed; the mail stays unread')
    try:
        if _inbound_failed(key, keep):
            app.logger.error(f'{label} Giving up on this mail; it is flagged in the mailbox')
            return 'give_up'
    except Exception:
        db.session.rollback()
        app.logger.exception(f'{label} Could not record the failed attempt')
    return 'retry'


# Anybody can have an address there, so the domain says nothing about a project
_PUBLIC_MAIL_DOMAINS = frozenset("""
    gmail.com googlemail.com gmx.de gmx.net gmx.at gmx.ch web.de t-online.de freenet.de
    arcor.de posteo.de mailbox.org outlook.com outlook.de hotmail.com hotmail.de live.com
    live.de msn.com yahoo.com yahoo.de icloud.com me.com mac.com aol.com proton.me
    protonmail.com mail.com mail.de bluewin.ch
""".split())


def _domain_projects():
    """{domain: project id} to preselect in forms: what staff set for a mail
    domain, else the one project all customers of the domain are in."""
    ours = {a.rpartition('@')[2] for a in core.own_addresses()}
    ours |= {address.rpartition('@')[2].lower() for address, in db.session.query(Employee.email)}
    seen = {}
    for customer in Customer.query.filter_by(is_active=True):
        domain = customer.email.rpartition('@')[2].lower()
        ids = [g.id for g in customer.groups]
        seen.setdefault(domain, set()).add(ids[0] if len(ids) == 1 else None)
    found = {domain: ids.pop() for domain, ids in seen.items()
             if len(ids) == 1 and None not in ids
             and domain not in _PUBLIC_MAIL_DOMAINS and domain not in ours}
    found.update({row.domain: row.group_id for row in MailDomain.query
                  if row.group_id})
    return found


def _apply_sender_project(ticket):
    """Put a mailed-in ticket into the project of a customer who has exactly one,
    or of a sender without one into the project set for their mail domain."""
    address = ticket.submitter_email.strip().lower()
    customer = mails._customer_by_email(address)
    if ticket.group_id or (customer and not customer.is_active):
        return
    group = None
    if customer and len(customer.groups) == 1:
        group = customer.groups[0]
    elif not (customer and customer.groups) and not _mail_employee(address):
        row = db.session.get(MailDomain, address.rpartition('@')[2])
        group = row.group if row else None
    if not group:
        return
    ticket.group = group
    core.log_event(ticket, 'group', to_value=ticket.group.name)
    db.session.commit()


def _confirm_inbound_ticket(ticket):
    """Assign the project of a mailed-in ticket and send the notifications.

    The pollers run outside any web request, so the public address needed for
    the status link has to come from APP_BASE_URL.
    """
    base_url = app.config.get('APP_BASE_URL')
    if not base_url:
        base_url = 'http://localhost:5000'
        app.logger.warning('APP_BASE_URL is not set; e-mail links will point to %s', base_url)
    _apply_sender_project(ticket)
    with app.test_request_context(base_url=base_url):
        mails.notify_submitter_confirmation(ticket)
        # Staff autoresponders could otherwise keep a loop going among themselves
        if not mails._over_sender_limit(ticket):
            mails.notify_responsible_new_ticket(ticket)


def _process_imap_inbox():
    """Connect to the configured IMAP mailbox and turn every unseen message into a ticket."""
    host = app.config.get('IMAP_HOST', '').strip()
    user = app.config.get('IMAP_USER', '').strip()
    password = app.config.get('IMAP_PASSWORD', '').strip()

    if not host:
        return
    if not (user and password):
        app.logger.warning('IMAP_HOST is set but IMAP_USER / IMAP_PASSWORD are missing.')
        return

    port    = app.config.get('IMAP_PORT', 993)
    use_ssl = app.config.get('IMAP_USE_SSL', True)

    try:
        M = imaplib.IMAP4_SSL(host, port) if use_ssl else imaplib.IMAP4(host, port)
        M.login(user, password)
        M.select('INBOX')
    except Exception as exc:
        app.logger.error(f'IMAP connection failed ({host}:{port}): {exc}')
        return

    try:
        status, data = M.search(None, 'UNSEEN')
        if status != 'OK' or not data[0]:
            return

        for msg_num in data[0].split():
            try:
                # PEEK leaves the mail unread until it has been stored
                status2, raw_data = M.fetch(msg_num, '(BODY.PEEK[])')
                if status2 != 'OK':
                    continue
                raw = raw_data[0][1]
                msg = _email_lib.message_from_bytes(raw)
                message_id = msg.get('Message-ID')
                key = (_inbound_key('imap', message_id, msg.get('From'), msg.get('Subject'),
                                    msg.get('Date'))
                       if message_id else _inbound_key('imap', raw.decode('latin-1')))
                sender = _email_lib.utils.parseaddr(msg.get('From', ''))[1].lower().strip()
                if core._is_new_ticket_notice(sender, msg.items()):
                    continue   # for the people reading the mailbox: stays unread

                def process():
                    from_addr = _email_lib.utils.parseaddr(msg.get('From', ''))[1].lower().strip()
                    subject = _decode_mime_words(msg.get('Subject', '')).strip() or '(No Subject)'
                    subject = ' '.join(subject.split())
                    body_html = _extract_email_body(msg)
                    return _store_inbound_mail(
                        key, from_addr, subject, body_html, msg.items(),
                        addressed=[a.lower() for _name, a in _email_lib.utils.getaddresses(
                            msg.get_all('To', []) + msg.get_all('Cc', []))],
                        load_files=lambda: _imap_files(msg),
                        full_text=_html_body_to_text(body_html))

                result = _try_inbound(key, f'[IMAP] Message {msg_num}:', process)
                if result == 'done':
                    M.store(msg_num, '+FLAGS', '\\Seen')
                elif result == 'give_up':
                    M.store(msg_num, '+FLAGS', '(\\Seen \\Flagged)')
            except Exception as exc:
                app.logger.error(f'[IMAP] Failed to handle message {msg_num}: {exc}')
                db.session.rollback()
    finally:
        try:
            M.close()
            M.logout()
        except Exception:
            pass


def _poll_exclusively(process_inbox):
    """Run one inbox poll unless another process is already doing so.

    Every Gunicorn worker has its own polling thread; two parallel runs would
    create each ticket twice. Returns False if the run was skipped.
    """
    with core._file_lock('mail-poll', blocking=False) as locked:
        if locked:
            process_inbox()
        return locked


def _imap_poll_loop():
    interval = app.config.get('IMAP_POLL_INTERVAL', 60)
    app.logger.info(f'[IMAP] Polling {app.config["IMAP_HOST"]} every {interval}s.')
    failures = 0
    while True:
        try:
            with app.app_context():
                _poll_exclusively(_process_imap_inbox)
            failures = 0
            time.sleep(interval)
        except Exception as exc:
            failures += 1
            backoff = min(interval * (2 ** failures), 3600)
            app.logger.error(f'[IMAP] Poll loop error (attempt {failures}, retry in {backoff}s): {exc}')
            time.sleep(backoff)


@app.cli.command('poll-imap')
def cli_poll_imap():
    """Manually trigger one IMAP inbox poll (for testing)."""
    with app.app_context():
        done = _poll_exclusively(_process_imap_inbox)
    print('Done.' if done else 'Skipped: another poll is currently running.')


# ---------------------------------------------------------------------------
# Inbound e-mail – Microsoft Graph API (Microsoft 365 shared mailbox)
# ---------------------------------------------------------------------------

_graph_token_cache: dict = {}   # keys: token, expires_at


def _get_graph_token() -> str:
    """Return a valid OAuth2 bearer token for Microsoft Graph, refreshing when needed."""
    now = time.time()
    if _graph_token_cache.get('token') and _graph_token_cache.get('expires_at', 0) > now + 30:
        return _graph_token_cache['token']

    tenant = app.config['AZURE_TENANT_ID']
    url = f'https://login.microsoftonline.com/{tenant}/oauth2/v2.0/token'
    resp = http_requests.post(url, data={
        'grant_type':    'client_credentials',
        'client_id':     app.config['AZURE_CLIENT_ID'],
        'client_secret': app.config['AZURE_CLIENT_SECRET'],
        'scope':         'https://graph.microsoft.com/.default',
    }, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    _graph_token_cache['token'] = data['access_token']
    _graph_token_cache['expires_at'] = now + data.get('expires_in', 3600)
    return _graph_token_cache['token']


def _graph_details(url, headers):
    """Text, new part of the text and headers of a mail. Raises if unavailable:
    without the headers an automatic mail cannot be recognised."""
    resp = http_requests.get(
        url, params={'$select': 'body,uniqueBody,internetMessageHeaders'},
        headers={**headers, 'Prefer': 'outlook.body-content-type="text"'}, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    body, unique = (data.get(name) or {} for name in ('body', 'uniqueBody'))
    text = body.get('content', '')
    if body.get('contentType', '').lower() == 'html':
        text = _mail_html_to_text(text)
    new = unique.get('content', '') if unique.get('contentType', '').lower() == 'text' else ''
    # Exchange writes images as "[alt text]"; only the HTML tells which those are
    if re.search(r'\[(?!cid:)[^\]]+\]', text + new):
        try:
            resp = http_requests.get(
                url, params={'$select': 'body'},
                headers={**headers, 'Prefer': 'outlook.body-content-type="html"'}, timeout=20)
            resp.raise_for_status()
            source = (resp.json().get('body') or {}).get('content', '')
            text = _drop_image_placeholders(text, source)
            new = _drop_image_placeholders(new, source)
        except Exception as exc:
            app.logger.warning('[Graph] HTML of a mail unavailable, placeholders stay: %s', exc)
    return text.strip(), new.strip(), [(h.get('name', ''), h.get('value', ''))
                                       for h in data.get('internetMessageHeaders') or []]


def _graph_sender(msg):
    return ((msg.get('from') or {}).get('emailAddress') or {}).get('address', '').lower().strip()


def _graph_key(msg):
    return _inbound_key('graph', msg.get('internetMessageId') or msg.get('id'),
                        msg.get('subject'), msg.get('receivedDateTime'))


def _graph_received(msg):
    """Arrival time as naive UTC, like all times in the database."""
    value = msg.get('receivedDateTime')
    return datetime.strptime(value[:19], '%Y-%m-%dT%H:%M:%S') if value else None


def _graph_files(msg, url, headers, text):
    """The attached files of a mail. Attached mails and cloud links are left out."""
    # hasAttachments is false for a mail that only has images within its text
    if not (msg.get('hasAttachments') or '[cid:' in text):
        return []
    files, page = [], f'{url}/attachments'
    while page:
        resp = http_requests.get(page, headers=headers, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        for item in data.get('value', []):
            if item.get('@odata.type') != '#microsoft.graph.fileAttachment':
                app.logger.info(f"[Graph] Attachment not imported: {item.get('name')}")
                continue
            content = base64.b64decode(item.get('contentBytes') or '')
            if len(content) > app.config['MAX_CONTENT_LENGTH']:
                content = None
            files.append({'name': item.get('name') or 'attachment',
                          'type': (item.get('contentType') or '').lower(),
                          'cid': item.get('contentId'), 'inline': bool(item.get('isInline')),
                          'data': content})
        page = data.get('@odata.nextLink')
    return files


def _graph_recipients(msg):
    found = (msg.get('toRecipients') or []) + (msg.get('ccRecipients') or [])
    addresses = ((r.get('emailAddress') or {}).get('address', '').strip().lower() for r in found)
    return [a for a in addresses if a]


def _is_from_us(msg):
    """A mail that names our own address as sender: possibly an answer written
    in the mail program. ``_is_authentic_answer`` decides whether it is one."""
    return core._is_own_address(_graph_sender(msg))


def _is_authentic_answer(msg, headers):
    """Anybody can write our address into the sender of a mail. Trusted are mails
    in "Sent Items" and copies Exchange marks as sent by an authenticated user of
    the organisation (it removes such headers from mails coming from outside)."""
    values = [str(value).strip().lower() for name, value in headers
              if name.lower() == 'x-ms-exchange-organization-authas']
    return bool(msg.get('sent')) or values == ['internal']


def _sent_mail_ticket(msg):
    """The ticket a mail sent from the mailbox belongs to, or None. A ticket
    whose submitter received the mail comes first."""
    recipients = _graph_recipients(msg)
    conversation = msg.get('conversationId')
    tickets = []
    if conversation:
        records = InboundMail.query.filter(
            InboundMail.conversation == _inbound_key('graph', conversation),
            InboundMail.ticket_id.isnot(None)).order_by(InboundMail.processed_at.desc())
        tickets = [t for t in (db.session.get(Ticket, r.ticket_id) for r in records) if t]
    for ticket in tickets:
        if mails._addresses_of(ticket.submitter_email) & set(recipients):
            return ticket
    for address in recipients:
        ticket = _replied_ticket(address, msg.get('subject'))
        if ticket:
            return ticket
    return tickets[0] if tickets else None


def _add_sent_mail(key, ticket, recipients, text, files, full_text, received, conversation):
    """Add an answer written in the mail program to its ticket, exactly once. It
    is visible to the customer if the submitter received it. Returns the
    message; nobody is mailed here."""
    when = received or datetime.utcnow()
    note = f"<p><em>Aus dem Support-Postfach an {escape(', '.join(recipients))}</em></p>"
    message = Message(
        ticket_id=ticket.id, employee_id=None, body=note + _EMPTY_LINE + _text_to_html(text),
        is_customer_visible=bool(mails._addresses_of(ticket.submitter_email) & set(recipients)),
        is_customer_reply=False, from_mailbox=True, created_at=when)
    db.session.add(message)
    changed = max(filter(None, (ticket.updated_at, when)))
    ticket.updated_at = changed
    flag_modified(ticket, 'updated_at')
    record = db.session.get(InboundMail, key) or InboundMail(key=key)
    record.processed_at, record.files_fetched = datetime.utcnow(), True
    record.ticket_id, record.conversation = ticket.id, conversation
    db.session.add(record)
    written = []
    try:
        if files:
            db.session.flush()
            _attach_mail_files(message, files, full_text, written)
        db.session.commit()
    except Exception:
        db.session.rollback()
        _remove_files(written)
        raise
    return message


def _sent_mail_outsider(msg, allowed=None):
    """Whom a mail written with our address approaches: the first outsider among
    its recipients who passes ``allowed``, if given."""
    outsiders = _external_recipients(_graph_sender(msg), _graph_recipients(msg))
    return next((a for a in outsiders if not allowed or allowed(a)), None)


def _store_sent_message(key, msg, url, headers, ticket, customer=None, notify=False):
    """Add a mail written with our address to ``ticket``. Without one it opens a
    ticket for ``customer``; ``notify`` then tells the responsible employees."""
    if _inbound_done(key):
        return
    text, unique, mail_headers = _graph_details(url, headers)
    authentic = _is_authentic_answer(msg, mail_headers)
    if not authentic:
        app.logger.warning(f'[Mail] Ignored mail claiming our address: {msg.get("subject")}')
    # Also left out: our own notifications and out-of-office notes
    if not authentic or _is_automatic_mail(mail_headers):
        db.session.add(InboundMail(key=key, processed_at=datetime.utcnow()))
        db.session.commit()
        return
    conversation = msg.get('conversationId')
    # The first mail of a ticket is kept whole, with what it quotes
    new = (unique or _strip_quoted_text(text)) if ticket else text
    files = _graph_files(msg, url, headers, text)
    received = _graph_received(msg)
    opened = not ticket
    if opened:
        when = received or datetime.utcnow()
        subject = (msg.get('subject') or '(No Subject)').strip()[:200]
        ticket = Ticket(submitter_email=customer, subject=subject, status='open',
                        locale=_ticket_locale(subject, (msg.get('body') or {}).get('content')),
                        body='<p><em>Per E-Mail aus dem Support-Postfach begonnen</em></p>',
                        created_at=when, updated_at=when)
        db.session.add(ticket)
        db.session.flush()
        db.session.add(TicketEvent(ticket_id=ticket.id, event_type='message_added',
                                   created_at=when))
    message = _add_sent_mail(key, ticket, _graph_recipients(msg), new, files, text, received,
                             _inbound_key('graph', conversation) if conversation else None)
    app.logger.info(f"[Mail] Sent mail {'opened' if opened else 'added to'} ticket #{ticket.id}")
    if not opened:
        if notify and message.is_customer_visible:
            try:
                _notify_mail_answer(ticket, message, _graph_recipients(msg))
            except Exception:
                db.session.rollback()
                app.logger.exception(f'[Mail] Notifications for ticket #{ticket.id} failed')
        return
    try:
        _apply_sender_project(ticket)
        if notify:
            with app.test_request_context(
                    base_url=app.config.get('APP_BASE_URL') or 'http://localhost:5000'):
                mails.notify_responsible_new_ticket(ticket, everybody=False)
    except Exception:
        db.session.rollback()
        app.logger.exception(f'[Mail] Notifications for ticket #{ticket.id} failed')


def _store_graph_message(key, msg, url, headers, **options):
    if _inbound_done(key):
        return None
    from_addr = _graph_sender(msg)
    subject = (msg.get('subject') or '(No Subject)').strip()
    text, unique, mail_headers = _graph_details(url, headers)
    conversation = msg.get('conversationId')
    return _store_inbound_mail(
        key, from_addr, subject, _text_to_html(text), mail_headers, reply_text=unique,
        full_text=text, load_files=lambda: _graph_files(msg, url, headers, text),
        conversation=_inbound_key('graph', conversation) if conversation else None,
        recipients=_graph_recipients(msg) if _is_authentic_answer(msg, mail_headers) else (),
        addressed=_graph_recipients(msg), **options)


def _graph_connect():
    """(request headers, mailbox URL). Raises if no token is available."""
    headers = {'Authorization': f'Bearer {_get_graph_token()}',
               'Content-Type': 'application/json'}
    return headers, f"https://graph.microsoft.com/v1.0/users/{app.config['GRAPH_MAILBOX'].strip()}"


def _graph_messages(headers, root, since=None):
    """Mails without their text: unread ones, or with ``since`` all from then on,
    oldest first. Junk, deleted mails and drafts are left out."""
    folders = {}
    for name in ('junkemail', 'deleteditems', 'drafts', 'sentitems'):
        resp = http_requests.get(f'{root}/mailFolders/{name}', headers=headers,
                                 params={'$select': 'id'}, timeout=20)
        resp.raise_for_status()
        folders[name] = resp.json()['id']
    sent = folders.pop('sentitems')
    excluded = set(folders.values())
    params = {
        '$select': 'id,internetMessageId,conversationId,parentFolderId,subject,from,'
                   'receivedDateTime,isRead,isDraft,hasAttachments,toRecipients,ccRecipients',
        '$top': 50,
    }
    if since:
        params['$filter'] = f'receivedDateTime ge {since:%Y-%m-%dT%H:%M:%SZ}'
        params['$orderby'] = 'receivedDateTime asc'
    else:
        params['$filter'] = 'isRead eq false'
    url = f'{root}/messages'
    found = []
    # Collect all pages first: marking mails read would shift the unread list
    while url:
        resp = http_requests.get(url, headers=headers, params=params, timeout=20)
        resp.raise_for_status()
        data = resp.json()
        found += [m for m in data.get('value', [])
                  if not m.get('isDraft') and m.get('parentFolderId') not in excluded]
        url, params = data.get('@odata.nextLink'), None
    for msg in found:
        msg['sent'] = msg.get('parentFolderId') == sent
    return sorted(found, key=lambda m: m.get('receivedDateTime') or '')


def _graph_sync_start():
    """Start of the window of a poll, or None to fetch unread mails only."""
    value = app.config.get('GRAPH_SYNC_SINCE')
    if not value:
        return None
    try:
        since = datetime.strptime(value, '%Y-%m-%d')
    except ValueError:
        app.logger.error(f'[Graph] GRAPH_SYNC_SINCE must be YYYY-MM-DD, not "{value}"; '
                         'fetching unread mails only')
        return None
    return max(since, datetime.utcnow() - timedelta(days=app.config['GRAPH_SYNC_LOOKBACK_DAYS']))


def _process_graph_inbox():
    """Fetch new messages from the M365 shared mailbox and create tickets."""
    if not app.config.get('GRAPH_MAILBOX', '').strip():
        app.logger.warning('[Graph] GRAPH_MAILBOX is not set.')
        return

    since = _graph_sync_start()
    try:
        headers, root = _graph_connect()
        messages = _graph_messages(headers, root, since)
    except Exception as exc:
        app.logger.error(f'[Graph] Failed to fetch messages: {exc}')
        return

    allowed = _sender_allowlist() if app.config['INBOUND_CUSTOMERS_ONLY'] else None
    for msg in messages:
        msg_id = msg.get('id')
        url = f'{root}/messages/{msg_id}'
        key = _graph_key(msg)
        record = db.session.get(InboundMail, key)
        if _is_from_us(msg):
            given_up = (record and record.attempts >= _INBOUND_MIN_ATTEMPTS
                        and datetime.utcnow() - record.created_at >= _INBOUND_RETRY_PERIOD)
            if given_up or _inbound_done(key):
                continue
            ticket = _sent_mail_ticket(msg)
            customer = None if ticket else _sent_mail_outsider(msg, allowed)
            if ticket or customer:
                received = _graph_received(msg)
                fresh = not received or datetime.utcnow() - received <= timedelta(hours=24)
                _try_inbound(key, f'[Graph] Sent message {msg_id}:',
                             lambda: _store_sent_message(key, msg, url, headers, ticket,
                                                         customer, notify=fresh),
                             keep=True)
            continue
        read = msg.get('isRead')
        if record and record.processed_at:
            if read:
                continue
            result = 'done'   # stored earlier; only the mailbox still says unread
        elif since and read and record and record.attempts >= _INBOUND_MIN_ATTEMPTS \
                and datetime.utcnow() - record.created_at >= _INBOUND_RETRY_PERIOD:
            continue          # given up; marking it unread tries again
        else:
            sender = _graph_sender(msg)
            # Spares a request per poll for strangers who answer no ticket
            if (allowed and not allowed(sender) and not _mail_employee(sender)
                    and not Ticket.query.filter(
                        Ticket.submitter_email == sender).first()):
                continue
            received = _graph_received(msg)
            # Older mails have probably been dealt with: nobody is mailed about them
            old = bool(since and received
                       and datetime.utcnow() - received > timedelta(hours=24))
            result = _try_inbound(
                key, f'[Graph] Message {msg_id}:',
                lambda: _store_graph_message(key, msg, url, headers, received=received,
                                             notify=not old),
                keep=bool(since))
        if result in ('retry', 'not_customer') or (read and result != 'give_up'):
            continue
        change = {'isRead': True}
        if result == 'give_up':
            change['flag'] = {'flagStatus': 'flagged'}
        try:
            http_requests.patch(url, headers=headers, json=change,
                                timeout=10).raise_for_status()
        except Exception as exc:
            app.logger.warning(f'[Graph] Could not mark message {msg_id} as read '
                               f'(needs Mail.ReadWrite): {exc}')


def _import_graph_history(since, apply, customers_only):
    """One-off import of past mails. Sends no mail and leaves the mailbox unchanged."""
    headers, root = _graph_connect()
    allowed = _sender_allowlist()
    counts = {'import': 0, 'known': 0, 'ignored': 0, 'failed': 0}
    strangers = {}
    for msg in _graph_messages(headers, root, since):
        key, sender = _graph_key(msg), _graph_sender(msg)
        subject = (msg.get('subject') or '(No Subject)').strip()
        if _inbound_done(key):
            counts['known'] += 1
        elif _is_from_us(msg):
            ticket = _sent_mail_ticket(msg)
            customer = None if ticket else _sent_mail_outsider(
                msg, allowed if customers_only else None)
            if not ticket and not customer:
                counts['ignored'] += 1
            elif not apply:
                counts['import'] += 1
                what = f'answer to #{ticket.id}' if ticket else f'mail to {customer}'
                click.echo(f"  {(msg.get('receivedDateTime') or '')[:10]}  sent {what}  "
                           f"{subject}")
            else:
                try:
                    _store_sent_message(key, msg, f"{root}/messages/{msg['id']}", headers,
                                        ticket, customer)
                    stored = db.session.get(InboundMail, key)
                    counts['import' if stored and stored.ticket_id else 'ignored'] += 1
                except Exception:
                    db.session.rollback()
                    app.logger.exception(f'[Graph] Import of sent mail "{subject}" failed')
                    counts['failed'] += 1
        elif _ignore_reason(sender, []):
            counts['ignored'] += 1
        elif (customers_only and not allowed(sender) and not _mail_employee(sender)
                and not _replied_ticket(sender, subject)):
            strangers[sender] = strangers.get(sender, 0) + 1
        elif not apply:
            counts['import'] += 1
            click.echo(f"  {(msg.get('receivedDateTime') or '')[:10]}  {sender}  {subject}")
        else:
            try:
                _store_graph_message(key, msg, f"{root}/messages/{msg['id']}", headers,
                                     received=_graph_received(msg), notify=False,
                                     customers_only=customers_only)
                counts['import' if _inbound_done(key) else 'ignored'] += 1
            except Exception:
                db.session.rollback()
                app.logger.exception(f'[Graph] Import of "{subject}" from {sender} failed')
                counts['failed'] += 1
    return counts, strangers


def _graph_poll_loop():
    interval = app.config.get('GRAPH_POLL_INTERVAL', 60)
    app.logger.info(f'[Graph] Polling {app.config["GRAPH_MAILBOX"]} every {interval}s.')
    failures = 0
    while True:
        try:
            with app.app_context():
                _poll_exclusively(_process_graph_inbox)
            failures = 0
            time.sleep(interval)
        except Exception as exc:
            failures += 1
            backoff = min(interval * (2 ** failures), 3600)
            app.logger.error(f'[Graph] Poll loop error (attempt {failures}, retry in {backoff}s): {exc}')
            time.sleep(backoff)


@app.cli.command('poll-graph')
def cli_poll_graph():
    """Manually trigger one Microsoft Graph inbox poll (for testing)."""
    with app.app_context():
        done = _poll_exclusively(_process_graph_inbox)
    print('Done.' if done else 'Skipped: another poll is currently running.')


@app.cli.command('import-mail')
@click.option('--since', required=True, type=click.DateTime(['%Y-%m-%d']),
              help='Import mails received from this date on (YYYY-MM-DD, UTC)')
@click.option('--apply', is_flag=True, help='Really import; without it only a preview')
@click.option('--customers-only/--all-senders', default=None,
              help='Default: INBOUND_CUSTOMERS_ONLY')
def cli_import_mail(since, apply, customers_only):
    """Import past mails from the Microsoft 365 mailbox, without sending any mail."""
    if not (app.config.get('AZURE_TENANT_ID') and app.config.get('GRAPH_MAILBOX')):
        raise click.ClickException('Microsoft Graph is not configured.')
    if customers_only is None:
        customers_only = app.config['INBOUND_CUSTOMERS_ONLY']
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        try:
            counts, strangers = _import_graph_history(since, apply, customers_only)
        except http_requests.RequestException as exc:
            raise click.ClickException(f'Mailbox not reachable: {exc}')
    click.echo(f"\n{'Imported' if apply else 'Would import'}: {counts['import']}   "
               f"already imported: {counts['known']}   ignored: {counts['ignored']}   "
               f"failed: {counts['failed']}")
    if strangers:
        click.echo('\nSkipped, neither customer nor listed domain (mails per sender):')
        for sender, n in sorted(strangers.items(), key=lambda item: (-item[1], item[0])):
            click.echo(f'  {n:4}  {sender}')
    if not apply:
        click.echo('\nPreview only, nothing was changed. Automatic mails are only '
                   'filtered during the import. Add --apply to import.')


def _split_mail_threads():
    """(ticket to keep, ticket to merge into it) for mail threads spread over
    several tickets. Only tickets nobody has worked on are merged away."""
    conversations = {}
    for record in InboundMail.query.filter(InboundMail.conversation.isnot(None),
                                           InboundMail.ticket_id.isnot(None)):
        conversations.setdefault(record.conversation, set()).add(record.ticket_id)
    pairs = []
    for ids in conversations.values():
        tickets = sorted(Ticket.query.filter(Ticket.id.in_(ids)).all(),
                         key=lambda t: (t.created_at, t.id))
        keep = tickets[:1]
        for ticket in tickets[1:]:
            untouched = (
                ticket.status == 'open' and not ticket.assignment
                and not TicketWatch.query.filter_by(ticket_id=ticket.id).count()
                and not Attachment.query.filter_by(ticket_id=ticket.id).count()
                and not InlineImage.query.filter_by(ticket_id=ticket.id).count()
                and not TicketEvent.query.filter(
                    TicketEvent.ticket_id == ticket.id,
                    TicketEvent.event_type.notin_(
                        ('email_received', 'customer_reply', 'group'))).count()
                and all(m.is_customer_reply for m in ticket.messages))
            target = next((t for t in keep if t.status != 'closed' and _may_join_thread(
                ticket.submitter_email.strip().lower(), t)), None)
            if untouched and target:
                pairs.append((target, ticket))
            else:
                keep.append(ticket)
    return pairs


def _merge_mail_ticket(target, ticket):
    sender = ticket.submitter_email.strip().lower()
    mails = [(ticket.body, ticket.created_at)]
    mails += [(m.body, m.created_at) for m in ticket.messages.order_by(Message.created_at)]
    for body, when in mails:
        _add_thread_mail(target, sender, body, when)
    InboundMail.query.filter_by(ticket_id=ticket.id).update({'ticket_id': target.id})
    db.session.flush()
    core._hard_delete_ticket(ticket.id)   # commits everything together


@app.cli.command('merge-mail-threads')
@click.option('--apply', is_flag=True, help='Really merge; without it only a preview')
def cli_merge_mail_threads(apply):
    """Merge tickets that were created from mails of the same thread."""
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        pairs = _split_mail_threads()
        for target, ticket in pairs:
            click.echo(f'  #{ticket.id} ({ticket.submitter_email}) -> #{target.id} '
                       f'({target.submitter_email})  {target.subject}')
            if apply:
                _merge_mail_ticket(target, ticket)
    click.echo(f"{'Merged' if apply else 'Would merge'}: {len(pairs)}")


def _fetch_mail_files(since, apply):
    """Add images and attachments to mails that were imported without them."""
    headers, root = _graph_connect()
    counts = {'mails': 0, 'files': 0, 'unmatched': 0, 'failed': 0}
    for msg in _graph_messages(headers, root, since):
        record = db.session.get(InboundMail, _graph_key(msg))
        if not record or not record.processed_at or record.files_fetched:
            continue
        received = _graph_received(msg)
        ticket = db.session.get(Ticket, record.ticket_id) if record.ticket_id else None
        target = None
        if ticket:
            # Imported mails carry the time of arrival as their creation time
            target = (ticket if ticket.created_at == received
                      else ticket.messages.filter(Message.created_at == received).first())
        if not target:
            counts['unmatched'] += 1
            continue
        if not (msg.get('hasAttachments') or '[cid:' in target.body):
            continue
        subject = msg.get('subject') or '(No Subject)'
        if not apply:
            counts['mails'] += 1
            click.echo(f'  #{ticket.id}  {_graph_sender(msg)}  {subject}')
            continue
        written = []
        try:
            url = f"{root}/messages/{msg['id']}"
            text = _graph_details(url, headers)[0]
            files = _graph_files(msg, url, headers, text)
            changed = ticket.updated_at   # loaded, so that it can be kept
            _attach_mail_files(target, files, text, written)
            ticket.updated_at = changed
            flag_modified(ticket, 'updated_at')
            record.files_fetched = True
            db.session.commit()
            counts['mails'] += 1
            counts['files'] += len(written)
        except Exception:
            db.session.rollback()
            _remove_files(written)
            app.logger.exception(f'[Graph] Files of "{subject}" could not be imported')
            counts['failed'] += 1
    return counts


@app.cli.command('fetch-mail-attachments')
@click.option('--since', required=True, type=click.DateTime(['%Y-%m-%d']),
              help='Mails received from this date on (YYYY-MM-DD, UTC)')
@click.option('--apply', is_flag=True, help='Really fetch; without it only a preview')
def cli_fetch_mail_attachments(since, apply):
    """Add missing images and attachments to tickets imported from the mailbox."""
    if not (app.config.get('AZURE_TENANT_ID') and app.config.get('GRAPH_MAILBOX')):
        raise click.ClickException('Microsoft Graph is not configured.')
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        try:
            counts = _fetch_mail_files(since, apply)
        except http_requests.RequestException as exc:
            raise click.ClickException(f'Mailbox not reachable: {exc}')
    click.echo(f"{'Updated' if apply else 'Would check'}: {counts['mails']} mails   "
               f"files stored: {counts['files']}   without matching entry: "
               f"{counts['unmatched']}   failed: {counts['failed']}")


def _show_staff_answers(since, apply):
    """Make mails of employees visible that were imported as internal notes
    although the submitter received them. Nobody is mailed."""
    headers, root = _graph_connect()
    counts = {'shown': 0, 'unmatched': 0, 'failed': 0}
    for msg in _graph_messages(headers, root, since):
        employee = _mail_employee(_graph_sender(msg))
        record = employee and db.session.get(InboundMail, _graph_key(msg))
        ticket = (db.session.get(Ticket, record.ticket_id)
                  if record and record.processed_at and record.ticket_id else None)
        if not ticket:
            continue
        if ticket.submitter_email.strip().lower() not in _graph_recipients(msg):
            continue
        # Imported mails carry the time of arrival as their creation time
        note = ticket.messages.filter(
            Message.created_at == _graph_received(msg), Message.employee_id == employee.id,
            Message.is_customer_visible.is_(False), Message.is_customer_reply.is_(False),
            Message.body.like('<p><em>E-Mail von %')).first()
        if not note:
            if not ticket.messages.filter(Message.created_at == _graph_received(msg),
                                          Message.is_customer_visible.is_(True)).first():
                counts['unmatched'] += 1
            continue
        subject = msg.get('subject') or '(No Subject)'
        try:
            mail_headers = _graph_details(f"{root}/messages/{msg['id']}", headers)[2]
        except Exception:
            app.logger.exception(f'[Graph] Mail "{subject}" could not be read')
            counts['failed'] += 1
            continue
        if not _is_authentic_answer(msg, mail_headers):
            continue
        counts['shown'] += 1
        click.echo(f"  #{ticket.id}  {note.created_at:%Y-%m-%d %H:%M}  "
                   f"{employee.email}  {subject}")
        if apply:
            note.is_customer_visible = True
            db.session.commit()
    return counts


@app.cli.command('show-staff-answers')
@click.option('--since', required=True, type=click.DateTime(['%Y-%m-%d']),
              help='Mails received from this date on (YYYY-MM-DD, UTC)')
@click.option('--apply', is_flag=True, help='Really change; without it only a preview')
def cli_show_staff_answers(since, apply):
    """Make answers of employees visible that were imported as internal notes."""
    if not (app.config.get('AZURE_TENANT_ID') and app.config.get('GRAPH_MAILBOX')):
        raise click.ClickException('Microsoft Graph is not configured.')
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        try:
            counts = _show_staff_answers(since, apply)
        except http_requests.RequestException as exc:
            raise click.ClickException(f'Mailbox not reachable: {exc}')
    click.echo(f"{'Made visible' if apply else 'Would make visible'}: {counts['shown']}   "
               f"without matching entry: {counts['unmatched']}   failed: {counts['failed']}")
    if not apply:
        click.echo('Preview only, nothing was changed. Add --apply to change.')


def _tidy_mail_body(body):
    """Apply ``_tidy_lines`` to the HTML of a mail that was stored without it."""
    body = body or ''
    if '\r' not in body and not _STORED_LINK_SUFFIX_RE.search(body):
        return body
    body = _STORED_LINK_SUFFIX_RE.sub('', body)
    text = body.replace('\r', '').replace(_EMPTY_LINE, '')
    text = text.replace('</p><p>', '\n\n').replace('<br>', '\n')
    return _paragraphs_to_html(_tidy_lines(text.removeprefix('<p>').removesuffix('</p>')))


@app.cli.command('tidy-mail-text')
@click.option('--apply', is_flag=True, help='Really change; without it only a preview')
def cli_tidy_mail_text(apply):
    """Remove superfluous empty lines and link suffixes from mailed-in entries."""
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        ids = {row[0] for row in db.session.query(InboundMail.ticket_id)
               .filter(InboundMail.ticket_id.isnot(None))}
        ids |= {row[0] for row in db.session.query(TicketEvent.ticket_id)
                .filter(TicketEvent.event_type == 'email_received')}
        entries = (Ticket.query.filter(Ticket.id.in_(ids)).all()
                   + Message.query.filter(Message.ticket_id.in_(ids)).all())
        changed = 0
        for entry in entries:
            body = _tidy_mail_body(entry.body)
            if body == entry.body:
                continue
            changed += 1
            if apply:
                if isinstance(entry, Ticket):
                    kept = entry.updated_at   # tidying is no activity on the ticket
                    entry.updated_at = kept
                    flag_modified(entry, 'updated_at')
                entry.body = body
        if apply:
            db.session.commit()
    click.echo(f"{'Changed' if apply else 'Would change'}: {changed} entries")


def _imported_entries():
    """Tickets and messages whose text came from a mail or from MantisBT. Texts
    written by employees in the editor are left out. A customer's reply in such a
    ticket cannot always be told apart from a mail; adding empty lines to it only
    keeps it looking as it did before."""
    mailed = {row[0] for row in db.session.query(TicketEvent.ticket_id)
              .filter(TicketEvent.event_type == 'email_received')}
    replied = {row[0] for row in db.session.query(InboundMail.ticket_id)
               .filter(InboundMail.ticket_id.isnot(None))}
    mantis = {row[0] for row in db.session.query(Ticket.id)
              .filter(Ticket.mantis_id.isnot(None))}
    for ticket in Ticket.query.filter(Ticket.id.in_(mailed | mantis)):
        yield ticket
    for msg in Message.query.filter(Message.ticket_id.in_(mailed | replied | mantis),
                                    Message.edited_at.is_(None)):
        body = msg.body or ''
        if (msg.from_mailbox or body.startswith('<p><em>E-Mail von ')
                or (msg.is_customer_reply and msg.ticket_id in mailed | replied | mantis)
                # MantisBT notes, unlike the editor, separate elements with line breaks
                or (msg.ticket_id in mantis and '</p>\n<' in body)):
            yield msg


def _mailed_in_tickets():
    """Tickets that were opened by a mail."""
    received = db.session.query(TicketEvent.ticket_id).filter(
        TicketEvent.event_type == 'email_received')
    return Ticket.query.filter(db.or_(
        Ticket.id.in_(received),
        Ticket.body.like('<p><em>Per E-Mail %'))).order_by(Ticket.id)


def _detected_locales():
    """(ticket, locale) for mailed-in and Mantis tickets whose language differs
    from the one their text is written in."""
    tickets = _mailed_in_tickets().all()
    seen = {t.id for t in tickets}
    tickets += [t for t in Ticket.query.filter(Ticket.mantis_id.isnot(None))
                .order_by(Ticket.id) if t.id not in seen]
    for ticket in tickets:
        messages = ticket.messages.order_by(Message.created_at).all()
        # What the customer wrote counts, then the whole thread
        written = [m.body for m in messages if m.is_customer_reply]
        locale = (ai._language_of([ticket.subject, ticket.body] + written, needed=1)
                  or _ticket_locale(ticket.subject, ticket.body, *[m.body for m in messages]))
        if locale != ticket.locale:
            yield ticket, locale


@app.cli.command('set-ticket-language')
@click.option('--apply', is_flag=True, help='Really change; without it only a preview')
def cli_set_ticket_language(apply):
    """Give mailed-in and Mantis tickets the language they are written in."""
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        changed = list(_detected_locales())
        for ticket, locale in changed:
            click.echo(f'  #{ticket.id}  {ticket.locale} -> {locale}  {ticket.subject[:60]}')
            if apply:
                core._set_locale_silently(ticket, locale)
        if apply:
            db.session.commit()
    click.echo(f"{'Changed' if apply else 'Would change'}: {len(changed)} tickets")


@app.cli.command('add-empty-lines')
@click.option('--apply', is_flag=True, help='Really change; without it only a preview')
def cli_add_empty_lines(apply):
    """Store the empty lines between paragraphs of imported entries."""
    with app.app_context(), core._file_lock('mail-poll') as _locked:
        changed = []
        for entry in _imported_entries():
            body = _add_empty_lines(entry.body)
            if body == entry.body:
                continue
            is_ticket = isinstance(entry, Ticket)
            changed.append(f'#{entry.id}  ticket text' if is_ticket else
                           f'#{entry.ticket_id}  message {entry.created_at:%Y-%m-%d %H:%M}')
            if apply:
                if is_ticket:
                    kept = entry.updated_at   # reformatting is no activity on the ticket
                    entry.updated_at = kept
                    flag_modified(entry, 'updated_at')
                entry.body = body
        for line in changed:
            click.echo(f'  {line}')
        if apply:
            db.session.commit()
    click.echo(f"{'Changed' if apply else 'Would change'}: {len(changed)} entries")
    if not apply:
        click.echo('Preview only, nothing was changed. Add --apply to change.')


def _fill_mantis_ids():
    """Take the Mantis number from the ``[mantis:N]`` mark of the internal title."""
    tickets = Ticket.query.filter(Ticket.mantis_id.is_(None),
                                  Ticket.internal_title.like('[mantis:%')).all()
    for ticket in tickets:
        match = re.match(r'\[mantis:(\d+)\]', ticket.internal_title)
        if match:
            # Not a change of the ticket: its date stays
            Ticket.query.filter_by(id=ticket.id).update(
                {'mantis_id': int(match.group(1)), 'updated_at': ticket.updated_at},
                synchronize_session=False)
    # A title which only repeats number and subject says nothing
    for ticket in Ticket.query.filter(Ticket.internal_title.like('[mantis:%'),
                                      Ticket.mantis_id.isnot(None)).all():
        if ticket.internal_title == f'[mantis:{ticket.mantis_id}] {ticket.subject}'[:200]:
            Ticket.query.filter_by(id=ticket.id).update(
                {'internal_title': None, 'updated_at': ticket.updated_at},
                synchronize_session=False)
    db.session.commit()


def _upgrade_tables():
    """Bring tables of an existing database up to the model: lower-case sender
    addresses, numbers which are never reused, indexes."""
    Ticket.query.filter(Ticket.submitter_email != db.func.lower(Ticket.submitter_email)).update(
        {'submitter_email': db.func.lower(Ticket.submitter_email),
         'updated_at': Ticket.updated_at}, synchronize_session=False)
    db.session.commit()
    db.session.remove()
    if db.engine.dialect.name == 'sqlite':
        core._keep_numbers([Employee.__table__, Customer.__table__, Ticket.__table__])
    inspector = db.inspect(db.engine)
    created = False
    for table in db.metadata.sorted_tables:
        have = {index['name'] for index in inspector.get_indexes(table.name)}
        for index in table.indexes:
            if index.name in have:
                continue
            try:
                index.create(db.engine)
                created = True
                app.logger.info('[startup] Added index %s', index.name)
            except Exception as exc:    # e.g. another worker was faster
                app.logger.warning('[startup] Index %s not created: %s', index.name, exc)
    if created and db.engine.dialect.name == 'sqlite':
        with db.engine.begin() as connection:
            connection.exec_driver_sql('ANALYZE')   # lets SQLite choose well
