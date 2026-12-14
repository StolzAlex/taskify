# Taskify – Manager-Handbuch

Dieses Handbuch ergänzt das [Mitarbeiter-Handbuch](/help?manual=manual-employee) um die zusätzlichen Funktionen, die Managern zur Verfügung stehen.

## Inhaltsverzeichnis

1. [Kundenkonten](#1-kundenkonten)
2. [Kundenprojekte](#2-kundenprojekte)
3. [Mitarbeiter bearbeiten](#3-mitarbeiter-bearbeiten)

---

## 1. Kundenkonten

Gehen Sie zu **Kunden** in der Navigationsleiste.

### Kundenkonto erstellen

1. Füllen Sie im Formular *Kunden erstellen* die Felder **Name** und **E-Mail** aus.
2. Weisen Sie den Kunden optional einem oder mehreren **Projekten** zu.
3. Klicken Sie auf **Erstellen**.

Der Kunde erhält eine E-Mail mit einem Einrichtungslink, über den er sein eigenes Passwort festlegen kann.

### Kunden bearbeiten

Klicken Sie auf das Stift-Symbol in einer Kundenzeile, um Name, E-Mail, Projektzugehörigkeit oder Passwort zu ändern. Um das Passwort eines Kunden zurückzusetzen, geben Sie im Bearbeitungsformular ein neues Passwort ein; lassen Sie das Feld leer, um das aktuelle Passwort beizubehalten.

### Deaktivieren / Reaktivieren

Klicken Sie auf **Deaktivieren**, um eine Anmeldung zu verhindern, ohne den Kunden oder seine Tickets zu löschen. Klicken Sie auf **Aktivieren**, um den Zugang wiederherzustellen.

---

## 2. Kundenprojekte

Projekte ermöglichen die Organisation von Kunden nach Unternehmen oder Team. Sie dienen auch als Filter im Ticket-Dashboard, damit Mitarbeiter schnell die Tickets eines Projekts anzeigen können.

Ein Ticket kann auf der Ticket-Detailseite einem Projekt zugewiesen werden – alle Kunden dieses Projekts können es dann im Tab **Projekttickets** einsehen.

### Projekt erstellen

Geben Sie im Formular *Kunden erstellen* oder im Bearbeitungs-Modal im Feld **Neues Projekt hinzufügen…** einen neuen Projektnamen ein. Das Projekt wird beim Speichern automatisch angelegt.

### Kunden Projekten zuweisen

Wählen Sie beim Erstellen oder Bearbeiten eines Kunden ein oder mehrere Projekte aus der Mehrfachauswahl-Liste. Halten Sie **Strg/Cmd** gedrückt, um mehrere Projekte auszuwählen.

---

## 3. Mitarbeiter bearbeiten

Manager können **Mitarbeiter ohne Sonderrechte** (Staff) bearbeiten sowie ihr eigenes Profil ändern.

Gehen Sie zu **Admin → Mitarbeiter** und klicken Sie auf das Stift-Symbol in einer Staff-Zeile, um Name, E-Mail oder Passwort zu ändern.

> Manager können keine neuen Mitarbeiter anlegen, Konten deaktivieren oder andere Manager und Admins bearbeiten. Diese Aktionen erfordern Admin-Rechte.

## Weitere E-Mail-Adressen eines Kunden

Unter *Kunden* können Manager und Admins je Kunde weitere Adressen eintragen, etwa eine private. Mails von dort zählen wie Mails von der Hauptadresse: Sie bekommen das Projekt des Kunden, Antworten landen im Ticket, und der Kunde sieht diese Tickets im Portal. Antworten gehen an die Adresse, von der das Ticket kam. Anmelden kann sich der Kunde nur mit der Hauptadresse. Tragen Sie nur Adressen ein, die sicher dieser Person gehören: Ihr Konto sieht alle Tickets dieser Adresse.

## Alte Mantis-Links

`/mantis-tickets/<Nummer>` leitet auf das Ticket weiter, das aus dem Mantis-Fall mit dieser Nummer importiert wurde. Wer nicht angemeldet ist, meldet sich zuerst an. Kunden sehen nur Tickets, die sie auch sonst sehen dürfen. Damit alte Links weiter funktionieren, leiten Sie auf dem früheren Mantis-Server `view.php?id=<Nummer>` hierher um.
