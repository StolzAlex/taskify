# Mail

Read this before changing outgoing mails, `inbound.py` or anything that decides who gets a mail.

## Outgoing (`mails.py`)

- Everything goes through `mails.send_email`; tests patch `mails.send_email`, so never import the function into another module under a different name.
- Subject of every mail about a ticket: `#<id> <subject> (<project>)` (`_ticket_subject`). It stays the same whatever happened, so mail programs keep one thread. All mails of a ticket refer to a common first message that was never sent (`_thread_headers`, `thread_key`, built from the token). Answers are matched to their ticket by the number plus either those headers or the title (`_referenced_ticket`, `_tagged_ticket` in `inbound.py`). Do not change the subject format or the headers without checking both directions and the self-tests `Subject of ticket mails` and `Mails of a ticket form one thread`.
- All mails are HTML with a plain-text part, layout in `templates/mail/layout.html` (headings barely larger than the text). Contacts get the ticket's `locale`; employees and password mails get `BABEL_DEFAULT_LOCALE`. Use `force_locale` when rendering for someone else.
- Contacts never get internal notes; employees' mails mark internal notes as internal. A status change asks whether the submitter gets a mail; the UI says whether one was sent.
- Setting `CUSTOMER_AUTO_MAILS=false` stops confirmations and status mails to contacts, not employees' answers or password mails.
- Answers of employees that go to a contact are copied to "Sent Items" of the mailbox (`MAIL_SENT_COPY`, Graph).
- Mail to `Customer` accounts is sent as invitations with a setup link; do not invite twice (`can_be_invited`).

## Loops and abuse

- Never mail or accept mail from our own addresses (`own_addresses()`: `MAIL_DEFAULT_SENDER`, `IMAP_USER`, `GRAPH_MAILBOX`, `MAIL_OWN_ADDRESSES`). The one exception is `NEW_TICKET_NOTIFY`.
- Outgoing mails carry `Auto-Submitted: auto-generated`; incoming automatic mails (auto-replies, bounces, bulk, anything marked `Auto-Submitted`) are ignored, marked read and logged (`_is_automatic_mail`).
- More than `CONFIRMATION_LIMIT_PER_HOUR` tickets per sender and hour: no further confirmations. Anonymous form submissions are rate limited.

## Incoming (`inbound.py`)

- Microsoft Graph has priority over IMAP when Azure credentials and `GRAPH_MAILBOX` are set. A mail stays unread until it is stored as a ticket or reply; failures are retried and after 24 hours (and 5 attempts) it is flagged. `InboundMail` records what was seen.
- `INBOUND_CUSTOMERS_ONLY=true`: only active contacts, and senders of domains listed under Admin, Mail Domains, open tickets. Replies to a sender's own ticket are always accepted. Other mails stay in the mailbox untouched.
- An employee's mail is visible to the contact only if the submitter is in To or Cc and Exchange marks it as internally authenticated, else it is an internal note (always with IMAP).
- Maintenance commands (`flask --app app <name>`): they show a preview and change data only with `--apply`. Back up first; they never send mail. Follow this pattern for new ones.
- Test mail code with fixtures, never a real mailbox. Tests have no network.

For the user-facing description of all of this see "Incoming mail" and "Mail loops" in `README.md`; update it together with the code.
