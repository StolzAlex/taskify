# Taskify – Manager Guide

This guide covers everything in the [Employee Guide](/help?manual=manual-employee) **plus** the additional capabilities available to managers.

## Table of Contents

1. [Contact Accounts](#1-contact-accounts)
2. [Contact Projects](#2-contact-projects)
3. [Editing Employees](#3-editing-employees)

---

## 1. Contact Accounts

Go to **Contacts** in the navigation bar.

### Creating a account

1. Fill in the **Name** and **Email** fields in the *Create Contact* form.
2. Optionally assign the contact to one or more **Projects**.
3. Click **Create**.

A setup link is emailed to the contact. They use it to set their own password before logging in.

### Editing a contact

Click the pencil icon on any contact row to change their name, email, project assignments, or password. To reset a contact's password, enter a new password in the edit form; leave it blank to keep the current one.

### Deactivating / reactivating

Click **Deactivate** to prevent a contact from logging in without deleting their tickets. Click **Activate** to restore access.

### Deleting a contact

The trash icon opens a dialog. By default the contact is deleted and their name and email addresses are removed from their tickets and replies (the tickets stay and show a placeholder such as `deleted-12@invalid`). Tick **Also delete their tickets** to delete the tickets with their messages and attachments as well. This cannot be undone.

Names and addresses that someone wrote into the subject or text of a ticket are not found automatically. Backups keep the data until they expire (see the admin manual).

---

## 2. Contact Projects

Projects let you organise contacts by company or team. They also serve as a filter on the ticket dashboard, so agents can quickly focus on one project's tickets.

A ticket can be assigned to a project from the ticket detail page. By default every contact sees their own tickets only. Tick **See all tickets** for a project (under *Contacts*) if its contacts may see each other's tickets, in their **Project Tickets** tab; switching it off again also ends their watching of tickets in that project.

### Creating a project

In the *Create Contact* form or the edit modal, type a new project name in the **Add new project…** field. The project is created automatically when you save.

### Assigning contacts to projects

Select one or more projects from the multi-select list when creating or editing a contact. Hold **Ctrl/Cmd** to select multiple projects.

---

## 3. Editing Employees

Managers can edit **staff employees** (employees without admin or manager privileges) in addition to their own profile.

Go to **Admin → Employees** and click the pencil icon on a staff row to change their name, email, or password.

> Managers cannot create new employees, deactivate accounts, or edit other managers and admins. Those actions require admin privileges.

## Further e-mail addresses of a contact

Under *Contacts*, managers and admins can enter further addresses for a contact, such as a private one. Mails from them count like mails from the main address: they get the contact's project, replies join the ticket, and the contact sees these tickets in the portal. Answers go to the address the ticket came from. The contact logs in with the main address only. Enter only addresses which surely belong to this person: their account sees all tickets of that address.

## Old Mantis links

`/mantis-tickets/<number>` leads to the ticket imported from the Mantis issue with that number. Visitors who are not logged in log in first. Contacts only see tickets they may see anyway. To keep old links working, redirect `view.php?id=<number>` on the former Mantis server there.
