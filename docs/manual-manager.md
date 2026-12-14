# Taskify – Manager Guide

This guide covers everything in the [Employee Guide](/help?manual=manual-employee) **plus** the additional capabilities available to managers.

## Table of Contents

1. [Customer Accounts](#1-customer-accounts)
2. [Customer Projects](#2-customer-projects)
3. [Editing Employees](#3-editing-employees)

---

## 1. Customer Accounts

Go to **Customers** in the navigation bar.

### Creating a customer account

1. Fill in the **Name** and **Email** fields in the *Create Customer* form.
2. Optionally assign the customer to one or more **Projects**.
3. Click **Create**.

A setup link is emailed to the customer. They use it to set their own password before logging in.

### Editing a customer

Click the pencil icon on any customer row to change their name, email, project assignments, or password. To reset a customer's password, enter a new password in the edit form; leave it blank to keep the current one.

### Deactivating / reactivating

Click **Deactivate** to prevent a customer from logging in without deleting their tickets. Click **Activate** to restore access.

---

## 2. Customer Projects

Projects let you organise customers by company or team. They also serve as a filter on the ticket dashboard, so agents can quickly focus on one project's tickets.

A ticket can be assigned to a project from the ticket detail page. By default every customer sees their own tickets only. Tick **See all tickets** for a project (under *Customers*) if its customers may see each other's tickets, in their **Project Tickets** tab; switching it off again also ends their watching of tickets in that project.

### Creating a project

In the *Create Customer* form or the edit modal, type a new project name in the **Add new project…** field. The project is created automatically when you save.

### Assigning customers to projects

Select one or more projects from the multi-select list when creating or editing a customer. Hold **Ctrl/Cmd** to select multiple projects.

---

## 3. Editing Employees

Managers can edit **staff employees** (employees without admin or manager privileges) in addition to their own profile.

Go to **Admin → Employees** and click the pencil icon on a staff row to change their name, email, or password.

> Managers cannot create new employees, deactivate accounts, or edit other managers and admins. Those actions require admin privileges.

## Further e-mail addresses of a customer

Under *Customers*, managers and admins can enter further addresses for a customer, such as a private one. Mails from them count like mails from the main address: they get the customer's project, replies join the ticket, and the customer sees these tickets in the portal. Answers go to the address the ticket came from. The customer logs in with the main address only. Enter only addresses which surely belong to this person: their account sees all tickets of that address.

## Old Mantis links

`/mantis-tickets/<number>` leads to the ticket imported from the Mantis issue with that number. Visitors who are not logged in log in first. Customers only see tickets they may see anyway. To keep old links working, redirect `view.php?id=<number>` on the former Mantis server there.
