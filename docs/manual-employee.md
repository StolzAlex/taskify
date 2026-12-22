# Taskify – Employee Guide

## Table of Contents

1. [Logging In](#1-logging-in)
2. [The Dashboard](#2-the-dashboard)
3. [Opening a Ticket](#3-opening-a-ticket)
4. [Replying and Adding Notes](#4-replying-and-adding-notes)
5. [Changing Status](#5-changing-status)
6. [Assigning Tickets](#6-assigning-tickets)
7. [Watching Tickets](#7-watching-tickets)
8. [Searching](#8-searching)
9. [Email Notifications](#9-email-notifications)
10. [Language](#10-language)
11. [Project Assignment](#11-project-assignment)

---

## 1. Logging In

Go to `/login` and enter your email address and password.

If your account is linked to a GitHub profile, you can also click **Login with GitHub**.

---

## 2. The Dashboard

The dashboard shows all tickets in the system.

### Views

| Tab | Shows |
|-----|-------|
| **All** | Every ticket |
| **Mine** | Tickets assigned to you and unassigned tickets of the projects you are responsible for |
| **Watched** | Your own tickets, tickets you watch and all tickets of your projects |

The badge on each tab shows how many active tickets it contains.

### Summary cards

The cards at the top count tickets in the current view. Click a card to filter by it, click it again to remove the filter.

| Card | Meaning |
|------|---------|
| Reply pending | Active tickets where the contact wrote last |
| Open | Not yet being worked on |
| In Progress | Actively being handled |
| Unassigned | No assignee yet (hidden on the *Mine* tab) |
| Resolved this week | Resolved or closed in the last 7 days |

### Filters

- **Search box** — searches subject, description, messages, and submitter email. Press **/** to jump into it.
- **Status drop-down** — shows *Open & In Progress* by default; *All Statuses* includes resolved and closed tickets. This choice is remembered. Or filter by a single status.
- **Project list** (left of the tickets, appears when projects exist) — click to filter by project or by *No project*. The number shows how many tickets of that project match the other filters; projects with none are listed under *Without matches*.
- **Clear** — removes all active filters.

Resolved and closed tickets are hidden by default. Choose *All Statuses* to show them.

### Reply pending badge

A yellow badge on a ticket row means the contact has replied and is waiting for a response from your team. It only appears on open and in-progress tickets: once you set a ticket to *Resolved* or *Closed* it disappears. If the contact writes again after that, the ticket is opened again and marked anew.

If a message needs no answer (for example a short "thank you"), click **No reply needed** in the *Workflow* box of the ticket. The badge disappears and the next message of the contact brings it back. If that message only reopened a resolved ticket, the ticket is resolved again; the contact gets no e-mail about it.

Each ticket in the list has its subject on the first line. Below it, in small type, are the ticket number, the project, the submitter, the number of messages and, if you watch the ticket, an eye. Status, assignee and age stand on the right. The activity heatmap sits below the ticket list. On phones the list shows each ticket as its own block with the same lines and, below them, status, assignee and age.

---

## 3. Opening a Ticket

Click the ticket subject or ID to open the detail view.

Links that plain-text mails write as `text<https://…>` are shown as a link on the text. If the target is a different host than the text names, it follows in brackets; hover to see the full address.

**Message colour coding:**

| Border colour | Meaning |
|---------------|---------|
| Orange | Contact message |
| Green | Staff reply visible to the contact |
| Grey | Internal note — staff only |

The **sidebar** on the right contains all actions: status, assignee, watching, internal title, project assignment, and ticket info.

Messages and events (status changes, assignments, file uploads) form one chronological **timeline** below the ticket description, as on GitHub.

---

## 4. Replying and Adding Notes

1. Type in the editor at the bottom of the ticket.
2. Optionally attach a file using the file upload field.
3. Check **Visible to contact (sends email)** to send the message to the submitter.
   Leave it unchecked to write an internal note that only staff can see.
4. Click **Send**.

You can edit your own messages after sending using the pencil icon.

---

## 5. Changing Status

Use the *Change Status* panel in the sidebar.

| Status | Meaning |
|--------|---------|
| Open | Received — not yet being worked on |
| In Progress | Actively being handled |
| Resolved | Fixed — awaiting confirmation from submitter |
| Closed | Fully closed, no further action expected |

The question before a status change has a box **Notify the submitter by e-mail**. It is ticked if status e-mails are sent automatically (contacts: only if switched on in the configuration); untick or tick it to decide for this change.

---

## 6. Assigning Tickets

Use the *Assignee* panel in the sidebar. Select an employee and confirm; like status and project, the drop-down acts directly, without a separate button. The assigned employee receives an email notification. Select *Unassigned* to remove the current assignee. In the **ticket list** you can do this directly: clicking the assignee opens a menu to assign, take over or remove, and clicking the status badge opens a menu to change the status. Every change asks for confirmation first; assigning and status changes mention that an e-mail is sent.

---

### Project responsibility

An administrator can make you **responsible for projects** when creating or editing your account:

- Unassigned tickets of those projects appear under *Mine* (marked *via project*). Once somebody is assigned, you find the ticket under *Watched*.
- You receive an e-mail when a new ticket without assignee is submitted in, or moved to, one of your projects. See *Assigning projects*.
- The ticket page lists who is *Responsible*.
- **Take over** (on the ticket page, or in the list next to *via project*) makes you the assignee with one click.
- When a contact replies to a ticket without assignee, the e-mail goes to the responsible employees, or to all employees if there are none.

### Writing to contacts by e-mail

If you write to an outsider from your mail program with the support address in CC, a ticket is opened with **the outsider as submitter** (the first in To, else in CC). Your mail appears in it as an answer visible to the contact, nobody gets a confirmation, and their reply to the support address is added to the same ticket. The same applies to new mails you send to an outsider from the support mailbox itself (if your administrator has set up the sync of sent mails). This works with Microsoft 365 only, not with IMAP. Note that it also applies when you forward a mail to an outsider.

### Language of a ticket

Under *Language* in the sidebar of a ticket you choose whether e-mails to the submitter are sent in German or English. Tickets opened by e-mail get the default language of the system; the language is not detected from the text.

### Replies by e-mail

When the submitter answers an e-mail from Taskify, the answer is added **to the existing ticket** as a contact reply, without the quoted history. The subject must still contain the ticket number, and the mail program must have kept the reply headers; without them the subject has to start with number and title (e.g. `#12 Title (Project)`, or `#12 Title` without a project; answers to older e-mails with `[Taskify] … (#12)` still work) and the mail must come from the submitter's address. A resolved ticket is reopened. Replies about closed tickets, and all other mail, create a new ticket as before. Automatic replies (such as out-of-office notices) about a ticket are ignored. Attachments are not imported.

When an employee replies to a notification to the support mailbox, the reply is stored without the quote as an internal note on the ticket, also on closed tickets. If the submitter is among the recipients and the sender is proven, it is an answer visible to the contact.

### Assigning projects

If a contact belongs to **exactly one** project, their tickets get it automatically when they are logged in or send an e-mail from their address. All other projects are assigned **only by employees, managers or admins**: on the ticket page in the *Project* panel with **Save**, or when creating a ticket. This applies to contacts with several projects, guests and unknown senders; find their tickets under *No project* in the project list. Once a ticket has a project, that project's contacts see it and the responsible employees are notified. **Suggest project** (using AI) only preselects; it applies when you **Save**. E-mail sender addresses can be forged.

### AI assistance

Everything the AI does looks the same: a flat light teal, the sparkles symbol and an **AI** tag. Whatever it writes or preselects is only a suggestion until you send or save it. Buttons that save or confirm are slate grey, all other buttons light blue. Independently of the AI, **Reply** in the ticket header jumps to the editor, **Ctrl+Enter** (⌘+Enter) sends, the send button says whether the contact gets the message (**Send to contact**) or not (**Save internal note**, with a tinted editor), and **Copy link** copies the public link (HTTPS only).

If the AI features are enabled, a field for an optional **direction** sits below the reply editor in the **Writing assistant** box. One button does both: with an empty editor it reads **Suggest reply** and writes a new answer. With text already in the editor it reads **Revise draft** and improves that text while keeping its content and commitments; the direction then acts as an instruction, such as "friendlier" or "shorter". To get a completely new answer, clear the editor first. **Restore previous text** brings your own text back; the revised version loses formatting. The **briefing** names problem, status and next step; if an action fits (reply, take over, set to in progress, resolve, close), it appears as a button below. Nothing happens until you click it. Check every suggestion before sending it. **Internal notes** are not given to the AI for reply suggestions and revisions; the briefing still uses them. With AWS Bedrock the AI also sees embedded images such as screenshots in reply suggestions and briefings (at most 20, the newest first; not small icons or images in folded signatures), unless your administrator has switched this off. File attachments are not passed on. The same assistant is available when you reply on the status page of a ticket (`/status/…`) while logged in. Such a reply counts as a reply of the support team: it is visible to the contact and sent to them by email.

Under **AI instructions** in the user menu you can set your own system prompt for each AI function: *Suggest reply*, *Revise draft*, *Briefing*, *Suggest title* and, for new tickets, *Write description* and *Suggest subject*. They apply only to you; an empty field means the default. Without own instructions for *Revise draft*, those for *Suggest reply* apply there too.

Briefings are always written in the language of your interface. Reply suggestions and title suggestions use the language the ticket is written in (German or English), whatever language your interface is set to. A revised draft keeps its own language. Suggested and revised replies get a greeting and a closing with your name. Under **AI instructions**, in *Closing and signature*, you can set that name (otherwise your user name) and a signature, which is appended unchanged below each suggested or revised reply. If you saved your own reply instructions earlier that say "no greeting", remove that sentence, as your instructions take precedence.

The tones *Formal*, *Friendly* and *Steps* below the reply editor each have a template with form of address, greeting and closing. Under **AI instructions**, in *Reply tone*, you can change each of them for yourself. Your instructions for *Suggest reply* take precedence. Form of address, greeting and closing normally follow the way the contact writes ("du" or "Sie", name, "Liebe …", "Hallo …"); the tone template only decides where the contact gives no clue. A contact who signs with the first name only ("Viele Grüße, Steffen") is greeted by it, still with "Sie". "Du" is used only if the team has already used it in replies to this contact or, failing that, the contact does. For each tone you can also fix a *Greeting* and a *Closing formula*; a filled field always applies.

**Find overdue tickets** on the dashboard lets the AI check the open and in-progress tickets of the selected view (*All*, *Mine*, *Watched*) and project; search and other filters do not apply. It lists at most 8 tickets that clearly need action, one line each with the days waited and a short next step, for example a contact waiting for an answer or a promised date that has passed. Internal notes are read too, but do not count as an answer. Tickets with a message within the last three days are skipped unless the contact has been waiting longer, and at most 20 tickets are checked per run, those waiting longest first. Nothing is changed or sent.

On the **New Ticket** form, *On behalf of* names the submitter; it does not assign the ticket. Choose the **assignee** and **watchers** (staff or contacts) there too. Contacts cannot watch internal tickets.

When creating a ticket, the **Writing assistant** below the description writes it from the subject and your direction, or revises your text; **Suggest subject** derives the subject from the description.

You can change subject and description of tickets you submitted yourself (also on behalf of somebody) with the pencil in the ticket header. The change is noted in the timeline; no e-mail is sent.

**Find matching issue/PR** (in the *GitHub* panel) lets the AI form search terms, searches your GitHub organisation and shows up to three matching issues or pull requests with a reason; **Link** applies one. If nothing fits, a repository for a new issue is suggested, which you create with **Create Issue**.

**Suggest repository** (in the *GitHub* panel, before creating an issue) picks the fitting repository from the subject, description, project and the repositories used earlier in that project. The issue is only created when you click **Create Issue**.

## 7. Watching Tickets

Click **Watch** in the sidebar to receive email updates for tickets not assigned to you. Click **Unwatch** to stop receiving them. The button is hidden when you are already the assignee, since you receive all notifications automatically.

Contacts can also watch tickets of their projects in the portal. Watching contacts receive every visible message by e-mail, never internal notes. A contact never sees tickets of other contacts: only the submitter and, if the project shares its tickets, the contacts of that project can be watchers; others are not added, with a notice.

---

## 8. Searching

Click the magnifier icon in the navigation bar or go to `/search`.

You can filter by any combination of: keyword, status, assignee, date range, and project. Results are paginated, and the URL reflects all active filters — bookmark or share it freely.

---

## 9. Email Notifications

| Event | Who receives an email |
|-------|-----------------------|
| Ticket assigned to you | You |
| New ticket | The employees responsible for the project; without a project or without any, all active employees |
| Contact replies | Assignee; if unassigned, the employees responsible for the project; if there are none, all active employees |
| Watched ticket updated | You |
| Status changed / message sent to contact | Submitter |

E-mails to employees about contact replies, new messages, mentions and new tickets contain the text (for a new ticket its description). Internal notes are marked as **internal** there; do not forward such e-mails to contacts. Attachments and images are not sent along, you see them in the ticket.

---

## 10. Language

Click the language button in the top navigation bar to switch between **English** and **German**. The preference is stored per browser session.

---

## 11. Project Assignment

Every ticket can be linked to a **project** from the sidebar. All contacts who are members of that project will see the ticket in their **Project Tickets** tab.

Select a project from the *Project* dropdown in the sidebar and confirm. Select *— No project —* to remove the assignment.

The sidebar shows "Visible to all contacts in **ProjectName**" when a project is set.

## Creating a ticket

**New Ticket** opens the form. Under **On behalf of** choose a contact or type an e-mail address; empty means yourself. **Internal** hides the ticket from contacts. For a ticket on somebody's behalf, **Tell the contact by e-mail** decides whether a confirmation is sent.

## Which version is running

At the bottom of every page, employees, managers and admins see the version of the installation, for example "Version 1.0.0 (4488eb3, 2026-12-21 14:05)": the release number, the build and the time it was put on the server. Contacts do not see it. Mention it when you report a problem.

## The dashboard updates itself

The dashboard checks once a minute whether something changed in the current view (a new ticket, a changed status, a new message). Next to the filters a short bar fills up until the next check (point at it to see "Updated 12 s ago"); while a check runs the small arrows turn. If something changed, the list, the figures, the project list and the activity feed are replaced without reloading the page.

Nothing is replaced while you are working: with a menu or dialog open, or while you type in a field, a bar "There are changes. Refresh" appears instead, and the page updates by itself as soon as you are done (or when you click **Refresh**). In a tab in the background it pauses ("Paused") and checks again when you return. If the connection or your login is gone, it says "No connection"; reload the page then.
