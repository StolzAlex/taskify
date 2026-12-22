# Taskify – Manager-Handbuch

Dieses Handbuch ergänzt das [Mitarbeiter-Handbuch](/help?manual=manual-employee) um die zusätzlichen Funktionen, die Managern zur Verfügung stehen.

## Inhaltsverzeichnis

1. [Kontakte](#1-kontakte)
2. [Projekte der Kontakte](#2-projekte-der-kontakte)
3. [Mitarbeiter bearbeiten](#3-mitarbeiter-bearbeiten)

---

## 1. Kontakte

Gehen Sie zu **Kontakte** in der Navigationsleiste.

### Kontakt anlegen

1. Füllen Sie im Formular *Kontakt anlegen* die Felder **Name** und **E-Mail** aus.
2. Weisen Sie den Kontakt optional einem oder mehreren **Projekten** zu.
3. Klicken Sie auf **Erstellen**.

Der Kontakt erhält eine E-Mail mit einem Einrichtungslink, über den er sein eigenes Passwort festlegen kann.

### Kontakt bearbeiten

Klicken Sie auf das Stift-Symbol in der Zeile eines Kontakts, um Name, E-Mail, Projektzugehörigkeit oder Passwort zu ändern. Um das Passwort eines Kontakts zurückzusetzen, geben Sie im Bearbeitungsformular ein neues Passwort ein; lassen Sie das Feld leer, um das aktuelle Passwort beizubehalten.

### Deaktivieren / Reaktivieren

Klicken Sie auf **Deaktivieren**, um eine Anmeldung zu verhindern, ohne den Kontakt oder seine Tickets zu löschen. Klicken Sie auf **Aktivieren**, um den Zugang wiederherzustellen.

### Kontakt löschen

Das Papierkorb-Symbol öffnet einen Dialog. Standardmäßig wird der Kontakt gelöscht, und sein Name und seine E-Mail-Adressen werden aus seinen Tickets und Antworten entfernt (die Tickets bleiben und zeigen einen Platzhalter wie `deleted-12@invalid`). Mit **Auch die Tickets dieses Kontakts löschen** werden zusätzlich die Tickets mit ihren Nachrichten und Anhängen gelöscht. Das lässt sich nicht rückgängig machen.

Namen und Adressen, die jemand in Betreff oder Text eines Tickets geschrieben hat, werden nicht automatisch gefunden. Backups behalten die Daten, bis sie ablaufen (siehe Admin-Handbuch).

---

## 2. Projekte der Kontakte

Projekte ermöglichen die Organisation von Kontakten nach Unternehmen oder Team. Sie dienen auch als Filter im Ticket-Dashboard, damit Mitarbeiter schnell die Tickets eines Projekts anzeigen können.

Ein Ticket kann auf der Ticket-Detailseite einem Projekt zugewiesen werden – alle Kontakte dieses Projekts können es dann im Tab **Projekttickets** einsehen.

### Projekt erstellen

Geben Sie im Formular *Kontakt anlegen* oder im Bearbeitungs-Modal im Feld **Neues Projekt hinzufügen…** einen neuen Projektnamen ein. Das Projekt wird beim Speichern automatisch angelegt.

### Kontakte Projekten zuweisen

Wählen Sie beim Erstellen oder Bearbeiten eines Kontakts ein oder mehrere Projekte aus der Mehrfachauswahl-Liste. Halten Sie **Strg/Cmd** gedrückt, um mehrere Projekte auszuwählen.

---

## 3. Mitarbeiter bearbeiten

Manager können **Mitarbeiter ohne Sonderrechte** (Staff) bearbeiten sowie ihr eigenes Profil ändern.

Gehen Sie zu **Admin → Mitarbeiter** und klicken Sie auf das Stift-Symbol in einer Staff-Zeile, um Name, E-Mail oder Passwort zu ändern.

> Manager können keine neuen Mitarbeiter anlegen, Konten deaktivieren oder andere Manager und Admins bearbeiten. Diese Aktionen erfordern Admin-Rechte.

## Weitere E-Mail-Adressen eines Kontakts

Unter *Kontakte* können Manager und Admins je Kontakt weitere Adressen eintragen, etwa eine private. Mails von dort zählen wie Mails von der Hauptadresse: Sie bekommen das Projekt des Kontakts, Antworten landen im Ticket, und der Kontakt sieht diese Tickets im Portal. Antworten gehen an die Adresse, von der das Ticket kam. Anmelden kann sich der Kontakt nur mit der Hauptadresse. Tragen Sie nur Adressen ein, die sicher dieser Person gehören: Ihr Konto sieht alle Tickets dieser Adresse.

## Alte Mantis-Links

`/mantis-tickets/<Nummer>` leitet auf das Ticket weiter, das aus dem Mantis-Fall mit dieser Nummer importiert wurde. Wer nicht angemeldet ist, meldet sich zuerst an. Kontakte sehen nur Tickets, die sie auch sonst sehen dürfen. Damit alte Links weiter funktionieren, leiten Sie auf dem früheren Mantis-Server `view.php?id=<Nummer>` hierher um.
