# Taskify – Mitarbeiter-Handbuch

## Inhaltsverzeichnis

1. [Anmelden](#1-anmelden)
2. [Das Dashboard](#2-das-dashboard)
3. [Ein Ticket öffnen](#3-ein-ticket-offnen)
4. [Antworten und Notizen](#4-antworten-und-notizen)
5. [Status ändern](#5-status-andern)
6. [Tickets zuweisen](#6-tickets-zuweisen)
7. [Tickets beobachten](#7-tickets-beobachten)
8. [Suche](#8-suche)
9. [E-Mail-Benachrichtigungen](#9-e-mail-benachrichtigungen)
10. [Sprache](#10-sprache)
11. [Projektzuweisung](#11-projektzuweisung)

---

## 1. Anmelden

Gehen Sie zu `/login` und geben Sie Ihre E-Mail-Adresse und Ihr Passwort ein.

Wenn Ihr Konto mit einem GitHub-Profil verknüpft ist, können Sie auch auf **Mit GitHub anmelden** klicken.

---

## 2. Das Dashboard

Das Dashboard zeigt alle Tickets im System.

### Ansichten

| Reiter | Zeigt |
|--------|-------|
| **Alle** | Jedes Ticket |
| **Meine** | Ihnen zugewiesene Tickets und nicht zugewiesene Tickets der Projekte, für die Sie verantwortlich sind |
| **Beobachtet** | Ihre eigenen Tickets, von Ihnen beobachtete und alle Tickets Ihrer Projekte |

Das Badge auf jedem Reiter zeigt die Anzahl der aktiven Tickets.

### Zusammenfassungskarten

Die vier Karten oben zählen Tickets in der aktuellen Ansicht. Klicken Sie auf eine Karte, um sofort nach diesem Status zu filtern.

| Karte | Bedeutung |
|-------|-----------|
| Offen | Noch nicht bearbeitet |
| In Bearbeitung | Wird aktiv behandelt |
| Nicht zugewiesen | Noch kein Bearbeiter (im Reiter *Meine* ausgeblendet) |
| Diese Woche gelöst | In den letzten 7 Tagen gelöst oder geschlossen |

### Filter

- **Suchfeld** — durchsucht Betreff, Beschreibung, Nachrichten und Absender-E-Mail.
- **Status-Auswahl** — zeigt standardmäßig *Offen & in Bearbeitung*; *Alle Status* schließt gelöste und geschlossene Tickets ein. Diese Wahl wird gespeichert. Alternativ filtern Sie nach einem einzelnen Status.
- **Projektliste** (links neben den Tickets, erscheint wenn Projekte vorhanden) — ein Klick filtert nach Projekt oder nach *Kein Projekt*. Die Zahl zeigt, wie viele Tickets mit den übrigen Filtern zum Projekt gehören; Projekte ohne Treffer stehen unter *Ohne Treffer*.
- **Zurücksetzen** — entfernt alle aktiven Filter.

Gelöste und geschlossene Tickets sind standardmäßig ausgeblendet. Wählen Sie *Alle Status*, um sie anzuzeigen.

### Badge „Antwort ausstehend"

Ein gelbes Badge in einer Ticketzeile bedeutet, dass der Kunde geantwortet hat und auf eine Rückmeldung wartet.

---

## 3. Ein Ticket öffnen

Klicken Sie auf den Ticketbetreff oder die ID, um die Detailansicht zu öffnen.

**Farbkodierung der Nachrichten:**

| Rahmenfarbe | Bedeutung |
|-------------|-----------|
| Orange | Kundennachricht |
| Grün | Mitarbeiterantwort (für den Kunden sichtbar) |
| Grau | Interne Notiz — nur für Mitarbeiter |

Die **Seitenleiste** rechts enthält alle Aktionen: Status, Bearbeiter, Beobachten, interner Titel, Projektzuweisung und Ticketinfo.

Nachrichten und Ereignisse (Statuswechsel, Zuweisungen, Datei-Uploads) stehen wie bei GitHub in einem gemeinsamen **Verlauf** unter der Ticketbeschreibung, in zeitlicher Reihenfolge.

---

## 4. Antworten und Notizen

1. Schreiben Sie im Editor am unteren Ende des Tickets.
2. Hängen Sie optional eine Datei über das Upload-Feld an.
3. Setzen Sie den Haken bei **Für den Kunden sichtbar (sendet E-Mail)**, um die Nachricht an den Einreicher zu senden.
   Lassen Sie den Haken weg, um eine interne Notiz zu schreiben, die nur Mitarbeiter sehen.
4. Klicken Sie auf **Senden**.

Eigene Nachrichten können Sie nachträglich mit dem Stift-Symbol bearbeiten.

---

## 5. Status ändern

Verwenden Sie das Panel *Status ändern* in der Seitenleiste.

| Status | Bedeutung |
|--------|-----------|
| Offen | Eingegangen – noch nicht in Bearbeitung |
| In Bearbeitung | Wird aktiv behandelt |
| Gelöst | Behoben – wartet auf Bestätigung des Einreichers |
| Geschlossen | Vollständig abgeschlossen, keine weiteren Maßnahmen erwartet |

Jede Statusänderung sendet eine Benachrichtigungs-E-Mail an den Einreicher.

---

## 6. Tickets zuweisen

Verwenden Sie das Panel *Bearbeiter* in der Seitenleiste. Wählen Sie einen Mitarbeiter und klicken Sie auf **Zuweisen**. Der zugewiesene Mitarbeiter erhält eine E-Mail-Benachrichtigung. Wählen Sie *Nicht zugewiesen*, um den aktuellen Bearbeiter zu entfernen.

---

### Projektverantwortung

Ein Administrator kann Sie beim Anlegen oder Bearbeiten Ihres Kontos als **verantwortlich für Projekte** eintragen:

- Nicht zugewiesene Tickets dieser Projekte stehen unter *Meine* (Markierung *über Projekt*). Sobald jemand als Bearbeiter eingetragen ist, finden Sie das Ticket unter *Beobachtet*.
- Sie erhalten eine E-Mail, wenn ein neues Ticket ohne Bearbeiter in einem Ihrer Projekte eingereicht oder einem Ihrer Projekte zugeordnet wird. Per E-Mail eingegangene Tickets erhalten automatisch das Projekt, wenn der Absender ein Kunde mit genau einem Projekt ist; alle anderen muss jemand zuordnen.
- Die Ticketseite zeigt unter *Verantwortlich*, wer zuständig ist.
- Mit **Übernehmen** (auf der Ticketseite oder in der Liste neben *über Projekt*) tragen Sie sich mit einem Klick als Bearbeiter ein.
- Antwortet ein Kunde auf ein Ticket ohne Bearbeiter, geht die E-Mail an die Verantwortlichen; gibt es keine, an alle Mitarbeiter.

## 7. Tickets beobachten

Klicken Sie in der Seitenleiste auf **Beobachten**, um E-Mail-Updates für Tickets zu erhalten, die Ihnen nicht zugewiesen sind. Klicken Sie auf **Nicht mehr beobachten**, um diese zu stoppen. Die Schaltfläche wird ausgeblendet, wenn Sie bereits der Bearbeiter sind, da Sie automatisch alle Benachrichtigungen erhalten.

---

## 8. Suche

Klicken Sie auf das Lupensymbol in der Navigationsleiste oder gehen Sie zu `/search`.

Sie können nach beliebigen Kombinationen filtern: Stichwort, Status, Bearbeiter, Datumsbereich und Projekt. Ergebnisse werden seitenweise angezeigt, und die URL spiegelt alle aktiven Filter wider – speichern oder teilen Sie sie beliebig.

---

## 9. E-Mail-Benachrichtigungen

| Ereignis | Wer erhält eine E-Mail |
|----------|------------------------|
| Ticket Ihnen zugewiesen | Sie |
| Kunde antwortet | Bearbeiter; ohne Bearbeiter die Verantwortlichen des Projekts; gibt es keine, alle aktiven Mitarbeiter |
| Beobachtetes Ticket aktualisiert | Sie |
| Status geändert / Nachricht an Kunden gesendet | Einreicher |

---

## 10. Sprache

Klicken Sie auf die Sprachschaltfläche in der oberen Navigationsleiste, um zwischen **Englisch** und **Deutsch** zu wechseln. Die Einstellung wird pro Browser-Sitzung gespeichert.

---

## 11. Projektzuweisung

Jedes Ticket kann über die Seitenleiste einem **Projekt** zugewiesen werden. Alle Kunden, die Mitglieder dieses Projekts sind, sehen das Ticket dann in ihrem Tab **Projekttickets**.

Wählen Sie ein Projekt aus dem Dropdown *Projekt* in der Seitenleiste und klicken Sie auf **Speichern**. Wählen Sie *— Kein Projekt —*, um die Zuweisung zu entfernen.

Die Seitenleiste zeigt „Sichtbar für alle Kunden in **Projektname**", wenn ein Projekt gesetzt ist.
