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

The four cards at the top count tickets in the current view. Click a card to filter by that status instantly.

| Card | Meaning |
|------|---------|
| Open | Not yet being worked on |
| In Progress | Actively being handled |
| Unassigned | No assignee yet (hidden on the *Mine* tab) |
| Resolved this week | Resolved or closed in the last 7 days |

### Filters

- **Search box** — searches subject, description, messages, and submitter email.
- **Status drop-down** — shows *Open & In Progress* by default; *All Statuses* includes resolved and closed tickets. This choice is remembered. Or filter by a single status.
- **Project list** (left of the tickets, appears when projects exist) — click to filter by project or by *No project*. The number shows how many tickets of that project match the other filters; projects with none are listed under *Without matches*.
- **Clear** — removes all active filters.

Resolved and closed tickets are hidden by default. Choose *All Statuses* to show them.

### Reply pending badge

A yellow badge on a ticket row means the customer has replied and is waiting for a response from your team.

---

## 3. Opening a Ticket

Click the ticket subject or ID to open the detail view.

**Message colour coding:**

| Border colour | Meaning |
|---------------|---------|
| Orange | Customer message |
| Green | Staff reply visible to the customer |
| Grey | Internal note — staff only |

The **sidebar** on the right contains all actions: status, assignee, watching, internal title, project assignment, and ticket info.

Messages and events (status changes, assignments, file uploads) form one chronological **timeline** below the ticket description, as on GitHub.

---

## 4. Replying and Adding Notes

1. Type in the editor at the bottom of the ticket.
2. Optionally attach a file using the file upload field.
3. Check **Visible to customer (sends email)** to send the message to the submitter.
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

Every status change sends an update email to the submitter.

---

## 6. Assigning Tickets

Use the *Assignee* panel in the sidebar. Select an employee and click **Assign**. The assigned employee receives an email notification. Select *Unassigned* to remove the current assignee.

---

### Project responsibility

An administrator can make you **responsible for projects** when creating or editing your account:

- Unassigned tickets of those projects appear under *Mine* (marked *via project*). Once somebody is assigned, you find the ticket under *Watched*.
- You receive an e-mail when a new ticket without assignee is submitted in, or moved to, one of your projects. See *Automatic project assignment*.
- The ticket page lists who is *Responsible*.
- **Take over** (on the ticket page, or in the list next to *via project*) makes you the assignee with one click.
- When a customer replies to a ticket without assignee, the e-mail goes to the responsible employees, or to all employees if there are none.

### Replies by e-mail

When the submitter answers an e-mail from Taskify, the answer is added **to the existing ticket** as a customer reply, without the quoted history. The subject must still carry the tag with the ticket number (e.g. `[Taskify] Ticket #12`) and the mail must come from the submitter's address. A resolved ticket is reopened. Replies about closed tickets, and all other mail, create a new ticket as before. Automatic replies (such as out-of-office notices) about a ticket are ignored. Attachments are not imported.

### Automatic project assignment

New tickets of logged-in customers and tickets received by e-mail get a project by themselves where possible:

1. **Customer with one project:** that project.
2. **Customer with several projects:** the project of their earlier tickets, if it was always the same; otherwise the AI chooses among *their* projects (if enabled).
3. **Unknown e-mail sender:** the project of their earlier tickets, otherwise the one project shared by all customers of the same company domain.

Unclear cases stay without project. On the ticket page, **Suggest project** helps; it only applies when you **Save**. Tickets of guests using the web form are never assigned automatically.

### AI assistance

If the AI features are enabled, a field for an optional **direction** sits below the reply editor. **Suggest reply** writes a new answer; **Revise draft** improves the text already in the editor while keeping its content and commitments. **Restore previous text** brings your own text back; the revised version loses formatting. The **briefing** and the **title suggestion** take hints too. Check every suggestion before sending it. **Internal notes** are not given to the AI for reply suggestions and revisions; the briefing still uses them.

**Suggest repository** (in the *GitHub* panel, before creating an issue) picks the fitting repository from the subject, description, project and the repositories used earlier in that project. The issue is only created when you click **Create Issue**.

## 7. Watching Tickets

Click **Watch** in the sidebar to receive email updates for tickets not assigned to you. Click **Unwatch** to stop receiving them. The button is hidden when you are already the assignee, since you receive all notifications automatically.

---

## 8. Searching

Click the magnifier icon in the navigation bar or go to `/search`.

You can filter by any combination of: keyword, status, assignee, date range, and project. Results are paginated, and the URL reflects all active filters — bookmark or share it freely.

---

## 9. Email Notifications

| Event | Who receives an email |
|-------|-----------------------|
| Ticket assigned to you | You |
| Customer replies | Assignee; if unassigned, the employees responsible for the project; if there are none, all active employees |
| Watched ticket updated | You |
| Status changed / message sent to customer | Submitter |

---

## 10. Language

Click the language button in the top navigation bar to switch between **English** and **German**. The preference is stored per browser session.

---

## 11. Project Assignment

Every ticket can be linked to a **project** from the sidebar. All customers who are members of that project will see the ticket in their **Project Tickets** tab.

Select a project from the *Project* dropdown in the sidebar and click **Save**. Select *— No project —* to remove the assignment.

The sidebar shows "Visible to all customers in **ProjectName**" when a project is set.
