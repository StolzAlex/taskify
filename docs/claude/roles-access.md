# Roles and access restrictions

Read this before adding a route, a page, a menu entry or anything that shows tickets, messages or files.

## Who exists

| Who | Model | Logs in with | Flags |
|---|---|---|---|
| Staff | `Employee` | e-mail + password (one login form for both kinds), or GitHub OAuth | none |
| Manager | `Employee` | same | `is_manager` |
| Admin | `Employee` | same | `is_admin` (wins over `is_manager`; both are never set together) |
| Contact | `Contact` | main e-mail + password (`session['contact_id']`); further addresses do not log in | `is_active` |
| Anonymous | none | the ticket's status link with its `token` | only if `PUBLIC_TICKETS=true` |

Employees and contacts are separate accounts and separate sessions. A deactivated contact is logged out on the next request.

## Guards

- `@login_required` for any employee page, `@contact_required` for the portal, `@manager_required` (manager or admin), `@admin_required`. A failing guard answers 403 (`abort(403)`), except for hidden internal tickets (404).
- Admin only: employees, mail domains, Mantis import, self-tests and mail test, renumbering and deleting tickets, view-as, bulk deletes.
- Manager and admin: contacts and projects (`/manager/...`), deleting messages.
- Staff: handling tickets (reply, internal note, status, assignment, watching, GitHub).
- Managers may edit staff, not other managers or admins. Admins may edit anyone except changing their own role. The last active admin cannot lose the role, and nobody can deactivate their own account.
- Test any new route for all five viewers (anonymous, contact, staff, manager, admin). `tests/test_app.py` has the page list; the route snapshot changes when you add a route.

## Which tickets a viewer sees

**Hard rule: a contact never sees a ticket of another contact.** The single, deliberate exception is a project with `shared_tickets` switched on: its own contacts see each other's tickets (and may watch them), nobody outside the project does. Everything below serves this rule; a change that could weaken it needs the user's explicit approval.

- **Employees** may open every ticket. Dashboard views: *Mine* (assigned to me, plus unassigned tickets of projects I am responsible for), *Watched*, *All*. The default view is *Mine* for staff, *All* for managers and admins; the choice is stored in `preferences`.
- **Contacts** see a ticket if `contact.owns(ticket.submitter_email)` (main or further address), or the ticket's project has `shared_tickets` and the contact belongs to it. A watch alone gives **no** access, and staff, the new-ticket form and the Mantis import may only add a contact as watcher if that contact may see the ticket anyway (`_contact_may_access` is checked there, in `notify_watchers` and when a watcher answers by mail). See `_contact_may_access` in `app.py`. `_require_ticket_access` is the guard to call.
- **Internal tickets** (`Ticket.is_internal`) are invisible to contacts and anonymous visitors (404): not listed, no mail, no watching, no attachments. Warn before hiding a ticket.
- **Messages:** a contact sees `is_contact_visible` messages and their own replies, never internal notes. Attachments of internal notes are refused to contacts as well (`serve_attachment_contact`). Mails to contacts never contain internal notes.
- **Anonymous:** the unguessable token in the status link is the access; with `PUBLIC_TICKETS=false` they are sent to the login. Closed and resolved tickets accept no replies.
- The AI features can be switched off for single employees (`ai_enabled`) and globally (`AI_ENABLED`); routes must refuse requests, not only hide buttons.

## View as

Admins can preview the app as manager, staff or as a given contact (`/admin/view-as`).

- Role preview: `_ViewAsProxy` overrides `is_admin` and `is_manager` for **templates only**. Route guards still use the real user, so the preview never grants or removes real rights.
- Contact preview: `view_as_contact_id` makes `get_current_contact()` return that contact. It must not write anything on their behalf (the last-seen time is not recorded), and it shows no staff pages.
- Manuals shown on `/help` depend on the previewed role.

## Rules for new code

- Check access on the server for every route, even if the button is hidden for the role.
- Use `_contact_may_access` and `_require_ticket_access` for anything per ticket; do not re-implement them.
- For files, check the message the attachment belongs to, not only the ticket.
- Add a check for new restrictions to the self-tests (see `testing.md`).
- `serve_inline_image` is the one place without a login check: the unguessable image id is the access (it must work in mails). Never expose these ids in lists or to other contacts.
- `IsolationTest` in `tests/test_app.py` walks the whole URL map as anonymous visitor, contact and neighbour of the same project. **Every route is staff-only by default**: it must refuse contacts and change nothing. A route that contacts or visitors may use belongs on one of the lists at the top of that class (`PUBLIC`, `CONTACT_PAGES`, `TICKET_BOUND`); a ticket route there is then hit by everyone without access. If the test fails for your new route, that is the check working: classify it, do not weaken the test. A route with a new kind of address argument needs a value in `IsolationTest.url`.
- The self-test `Contacts without access: all ticket routes` does the same on the running system with sentinel records (staff routes by GET and POST, except GitHub and AI, which would call out). Its requests run in an application context of their own, because a nested request would otherwise inherit the admin's login.
- Test isolation explicitly: two contacts of different projects (and one of a project with `shared_tickets`); the second must get 403 or no entry on the ticket page, attachments, dashboard, search, counters, mails and AI requests of the first. Counts and search hits leak too.
