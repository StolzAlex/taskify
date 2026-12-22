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

Die Karten oben zählen Tickets in der aktuellen Ansicht. Ein Klick auf eine Karte filtert danach, ein zweiter hebt den Filter wieder auf.

| Karte | Bedeutung |
|-------|-----------|
| Antwort ausstehend | Aktive Tickets, in denen der Kontakt zuletzt geschrieben hat |
| Offen | Noch nicht bearbeitet |
| In Bearbeitung | Wird aktiv behandelt |
| Nicht zugewiesen | Noch kein Bearbeiter (im Reiter *Meine* ausgeblendet) |
| Diese Woche gelöst | In den letzten 7 Tagen gelöst oder geschlossen |

### Filter

- **Suchfeld** — durchsucht Betreff, Beschreibung, Nachrichten und Absender-E-Mail. Die Taste **/** springt hinein.
- **Status-Auswahl** — zeigt standardmäßig *Offen & in Bearbeitung*; *Alle Status* schließt gelöste und geschlossene Tickets ein. Diese Wahl wird gespeichert. Alternativ filtern Sie nach einem einzelnen Status.
- **Projektliste** (links neben den Tickets, erscheint wenn Projekte vorhanden) — ein Klick filtert nach Projekt oder nach *Kein Projekt*. Die Zahl zeigt, wie viele Tickets mit den übrigen Filtern zum Projekt gehören; Projekte ohne Treffer stehen unter *Ohne Treffer*.
- **Zurücksetzen** — entfernt alle aktiven Filter.

Gelöste und geschlossene Tickets sind standardmäßig ausgeblendet. Wählen Sie *Alle Status*, um sie anzuzeigen.

### Badge „Antwort ausstehend"

Ein gelbes Badge in einer Ticketzeile bedeutet, dass der Kontakt geantwortet hat und auf eine Rückmeldung wartet. Es erscheint nur bei offenen Tickets und bei Tickets in Bearbeitung: Setzt du ein Ticket auf *Gelöst* oder *Geschlossen*, verschwindet es. Schreibt der Kontakt danach erneut, wird das Ticket wieder geöffnet und neu markiert.

Braucht eine Nachricht keine Antwort (zum Beispiel ein kurzes „Danke“), klicke im Kasten *Workflow* des Tickets auf **Keine Antwort nötig**. Das Badge verschwindet, und die nächste Nachricht des Kontakts bringt es zurück. Hatte diese Nachricht nur ein gelöstes Ticket wieder geöffnet, ist das Ticket danach erneut gelöst; der Kontakt erhält dazu keine E-Mail.

Jedes Ticket der Liste hat den Betreff in der ersten Zeile. Darunter stehen klein die Ticketnummer, das Projekt, der Einsender, die Anzahl der Nachrichten und, wenn du das Ticket beobachtest, ein Auge. Status, Bearbeiter und Alter stehen rechts. Die Aktivitäts-Heatmap steht unter der Ticketliste. Auf dem Handy zeigt die Liste jedes Ticket als eigenen Block mit denselben Zeilen und darunter Status, Bearbeiter und Alter.

---

## 3. Ein Ticket öffnen

Klicken Sie auf den Ticketbetreff oder die ID, um die Detailansicht zu öffnen.

Links, die reine Textmails als `Text<https://…>` schreiben, erscheinen als Link auf dem Text. Führt er zu einem anderen Host, als der Text nennt, steht dieser in Klammern dahinter; die volle Adresse sehen Sie beim Überfahren mit der Maus.

**Farbkodierung der Nachrichten:**

| Rahmenfarbe | Bedeutung |
|-------------|-----------|
| Orange | Nachricht des Kontakts |
| Grün | Mitarbeiterantwort (für den Kontakt sichtbar) |
| Grau | Interne Notiz — nur für Mitarbeiter |

Die **Seitenleiste** rechts enthält alle Aktionen: Status, Bearbeiter, Beobachten, interner Titel, Projektzuweisung und Ticketinfo.

Nachrichten und Ereignisse (Statuswechsel, Zuweisungen, Datei-Uploads) stehen wie bei GitHub in einem gemeinsamen **Verlauf** unter der Ticketbeschreibung, in zeitlicher Reihenfolge.

---

## 4. Antworten und Notizen

1. Schreiben Sie im Editor am unteren Ende des Tickets.
2. Hängen Sie optional eine Datei über das Upload-Feld an.
3. Setzen Sie den Haken bei **Für den Kontakt sichtbar (sendet E-Mail)**, um die Nachricht an den Einreicher zu senden.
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

Die Rückfrage vor einem Statuswechsel hat das Häkchen **Einreicher per E-Mail benachrichtigen**. Es ist gesetzt, wenn Status-Mails automatisch hinausgehen (bei Kontakten nur, wenn in der Konfiguration eingeschaltet); durch An- oder Abwählen entscheiden Sie für diesen Wechsel.

---

## 6. Tickets zuweisen

Verwenden Sie das Panel *Bearbeiter* in der Seitenleiste. Wählen Sie einen Mitarbeiter und bestätigen Sie; wie bei Status und Projekt wirkt die Auswahl direkt, ohne eigenen Knopf. Der zugewiesene Mitarbeiter erhält eine E-Mail-Benachrichtigung. Wählen Sie *Nicht zugewiesen*, um den aktuellen Bearbeiter zu entfernen. In der **Ticketliste** geht das auch direkt: Ein Klick auf den Bearbeiter öffnet ein Menü zum Zuweisen, Übernehmen oder Aufheben, ein Klick auf das Status-Badge ein Menü zum Ändern des Status. Vor jeder Änderung erscheint eine Rückfrage; bei Zuweisung und Statuswechsel mit dem Hinweis, dass eine E-Mail verschickt wird.

---

### Projektverantwortung

Ein Administrator kann Sie beim Anlegen oder Bearbeiten Ihres Kontos als **verantwortlich für Projekte** eintragen:

- Nicht zugewiesene Tickets dieser Projekte stehen unter *Meine* (Markierung *über Projekt*). Sobald jemand als Bearbeiter eingetragen ist, finden Sie das Ticket unter *Beobachtet*.
- Sie erhalten eine E-Mail, wenn ein neues Ticket ohne Bearbeiter in einem Ihrer Projekte eingereicht oder einem Ihrer Projekte zugeordnet wird. Siehe *Projekte zuordnen*.
- Die Ticketseite zeigt unter *Verantwortlich*, wer zuständig ist.
- Mit **Übernehmen** (auf der Ticketseite oder in der Liste neben *über Projekt*) tragen Sie sich mit einem Klick als Bearbeiter ein.
- Antwortet ein Kontakt auf ein Ticket ohne Bearbeiter, geht die E-Mail an die Verantwortlichen; gibt es keine, an alle Mitarbeiter.

### Kontakte per E-Mail anschreiben

Schreiben Sie einen Externen aus Ihrem Mailprogramm an und setzen die Support-Adresse in CC, entsteht ein Ticket mit **dem Externen als Einreicher** (der erste in An, sonst in CC). Ihre Mail steht darin als für den Kontakt sichtbare Antwort, niemand erhält eine Eingangsbestätigung, und seine Antwort an die Support-Adresse landet im selben Ticket. Dasselbe gilt für neue Mails, die Sie direkt aus dem Support-Postfach an einen Externen senden (sofern der Administrator den Abgleich der gesendeten Mails eingerichtet hat). Das funktioniert nur mit Microsoft 365, nicht mit IMAP. Das gilt auch, wenn Sie eine Mail an einen Externen weiterleiten.

### Sprache eines Tickets

In der Seitenleiste des Tickets legen Sie unter *Sprache* fest, ob die E-Mails an den Einreicher auf Deutsch oder Englisch verschickt werden. Tickets, die per E-Mail entstehen, erhalten die Standardsprache des Systems; die Sprache wird nicht aus dem Text erkannt.

### Antworten per E-Mail

Antwortet der Einsender auf eine E-Mail von Taskify, landet die Antwort als Antwort des Kontakts **im bestehenden Ticket**, ohne das zitierte Verlaufsmaterial. Voraussetzung: Der Betreff enthält noch die Ticketnummer und das Mailprogramm hat die Antwort-Header mitgeschickt; ohne diese muss der Betreff mit Nummer und Titel beginnen (z. B. `#12 Titel (Projekt)`, ohne Projekt `#12 Titel`; Antworten auf ältere Mails mit `[Taskify] … (#12)` funktionieren weiterhin) und die Mail kommt von der Adresse des Einsenders. Ein gelöstes Ticket wird dadurch wieder geöffnet. Bei geschlossenen Tickets und in allen anderen Fällen entsteht wie bisher ein neues Ticket. Automatische Antworten (z. B. Abwesenheitsnotizen) auf ein Ticket werden ignoriert. Anhänge werden nicht übernommen.

Antwortet ein Mitarbeiter auf eine Benachrichtigung an das Support-Postfach, wird die Antwort ohne das Zitat als interne Notiz am Ticket gespeichert, auch bei geschlossenen Tickets. Steht der Einsender mit im Empfängerkreis und ist der Absender gesichert, ist sie eine für den Kontakt sichtbare Antwort.

### Projekte zuordnen

Gehört ein Kontakt **genau einem** Projekt an, erhalten seine Tickets dieses Projekt automatisch, wenn er angemeldet ist oder von seiner Adresse eine E-Mail schickt. Alle anderen Projekte ordnen **nur Mitarbeiter, Manager oder Admins** zu: auf der Ticketseite im Bereich *Projekt* mit **Speichern** oder beim Anlegen eines Tickets. Das betrifft Kontakte mit mehreren Projekten, Gäste und unbekannte Absender; ihre Tickets stehen in der Projektliste unter *Kein Projekt*. Sobald ein Ticket ein Projekt hat, sehen dessen Kontakte es und die Verantwortlichen werden benachrichtigt. **Projekt vorschlagen** (mit KI) wählt nur vor; übernommen wird erst mit **Speichern**. Absenderadressen von E-Mails sind fälschbar.

### KI-Hilfen

Alles, was die KI tut, sieht gleich aus: einfarbiges helles Türkis, Funkel-Symbol und ein **KI**-Schild. Was sie schreibt oder vorauswählt, ist nur ein Vorschlag, bis Sie ihn senden oder speichern. Knöpfe, die speichern oder bestätigen, sind schiefergrau, alle übrigen hellblau. Unabhängig von der KI springt **Antworten** im Ticketkopf zum Editor, **Strg+Enter** (⌘+Enter) sendet, der Sendeknopf zeigt, ob der Kontakt die Nachricht erhält (**An Kontakt senden**) oder nicht (**Interne Notiz speichern**, mit eingefärbtem Editor), und **Link kopieren** kopiert den öffentlichen Link (nur mit HTTPS).

Sind die KI-Funktionen eingeschaltet, finden Sie unter dem Antwort-Editor im Kasten **Schreibassistent** ein Feld für die **Richtung** (optional). Ein einziger Button übernimmt beide Aufgaben: Ist der Editor leer, heißt er **Antwort vorschlagen** und schreibt eine neue Antwort. Steht schon Text im Editor, heißt er **Entwurf überarbeiten** und verbessert diesen Text, wobei Inhalt und Zusagen erhalten bleiben; die Richtung dient dann als Anweisung, etwa „freundlicher“ oder „kürzer“. Eine ganz neue Antwort erhalten Sie, indem Sie den Editor zuvor leeren. Mit **Vorherigen Text wiederherstellen** holen Sie Ihren Text zurück; Formatierungen gehen in der überarbeiteten Fassung verloren. Das **Briefing** nennt Problem, Stand und nächsten Schritt; passt dazu eine Aktion (antworten, übernehmen, in Bearbeitung setzen, lösen, schließen), erscheint sie als Knopf darunter. Ausgeführt wird sie erst auf Klick. Prüfen Sie jeden Vorschlag, bevor Sie ihn senden. **Interne Notizen** werden für Antwortvorschläge und Überarbeitungen nicht an die KI übergeben; das Briefing nutzt sie weiterhin. Mit AWS Bedrock sieht die KI bei Antwortvorschlägen und Briefings auch die eingebetteten Bilder, etwa Screenshots (höchstens 20, die neuesten zuerst; kleine Symbole und Bilder in eingeklappten Signaturen nicht), sofern die Administration das nicht abgeschaltet hat. Dateianhänge werden nicht mitgegeben. Denselben Assistenten haben Sie, wenn Sie angemeldet auf der Statusseite eines Tickets (`/status/…`) antworten. Eine solche Antwort gilt als Antwort des Supports: Der Kontakt sieht sie und erhält sie per E-Mail.

Unter **KI-Vorgaben** im Benutzermenü hinterlegen Sie eigene Systemprompts je KI-Funktion: *Antwort vorschlagen*, *Entwurf überarbeiten*, *Briefing* und *Titel vorschlagen* sowie für neue Tickets *Beschreibung formulieren* und *Betreff vorschlagen*. Sie gelten nur für Sie; ein leeres Feld bedeutet Standard. Ohne eigene Vorgaben für *Entwurf überarbeiten* gelten dort die für *Antwort vorschlagen*.

Briefings erscheinen immer in der Sprache Ihrer Oberfläche. Antwort- und Titelvorschläge verwenden die Sprache, in der das Ticket geschrieben ist (Deutsch oder Englisch), unabhängig von der Sprache Ihrer Oberfläche. Ein überarbeiteter Entwurf behält seine Sprache. Vorgeschlagene und überarbeitete Antworten erhalten eine Begrüßung und eine Abschlussformel mit Ihrem Namen. Unter **KI-Vorgaben** legen Sie im Abschnitt *Abschluss und Signatur* diesen Namen fest (sonst gilt Ihr Benutzername) sowie eine Signatur, die unverändert unter jede vorgeschlagene oder überarbeitete Antwort gesetzt wird. Falls Sie früher eigene Vorgaben für Antworten gespeichert haben, in denen „no greeting“ bzw. „keine Begrüßung“ steht, entfernen Sie diesen Satz, denn Ihre Vorgaben haben Vorrang.

Die Tonfälle *Förmlich*, *Freundlich* und *Schritte* unter dem Antwort-Editor haben je eine Vorlage mit Anrede, Begrüßung und Abschlussformel. Unter **KI-Vorgaben** können Sie jede in den Abschnitten *Tonfall* für sich anpassen. Ihre Vorgaben für *Antwort vorschlagen* haben Vorrang. Anrede, Begrüßung und Abschluss richten sich normalerweise danach, wie der Kontakt schreibt („du“ oder „Sie“, Name, „Liebe …“, „Hallo …“); die Tonfall-Vorlage entscheidet nur, wenn der Kontakt keinen Anhaltspunkt gibt. Wer nur mit dem Vornamen unterschreibt („Viele Grüße, Steffen“), wird mit diesem angesprochen, weiterhin mit „Sie“. Geduzt wird nur, wenn das Team den Kontakt in früheren Antworten schon geduzt hat oder, falls es noch keine gibt, der Kontakt selbst duzt. Je Tonfall können Sie außerdem *Begrüßung* und *Abschlussformel* fest vorgeben; ein ausgefülltes Feld gilt immer.

**Überfällige Tickets finden** im Dashboard lässt die KI die offenen und in Bearbeitung befindlichen Tickets der gewählten Ansicht (*Alle*, *Meine*, *Beobachtet*) und des Projekts prüfen; Suche und übrige Filter gelten dabei nicht. Sie listet höchstens 8 Tickets mit klarem Handlungsbedarf auf, je eine Zeile mit Wartetagen und kurzem nächsten Schritt, etwa wenn ein Kontakt auf Antwort wartet oder ein zugesagter Termin verstrichen ist. Interne Notizen werden mitgelesen, zählen aber nicht als Antwort. Tickets mit einer Nachricht innerhalb der letzten drei Tage werden übersprungen, sofern der Kontakt nicht schon länger wartet, und je Durchlauf werden höchstens 20 Tickets geprüft, die am längsten wartenden zuerst. Es wird nichts geändert oder versendet.

Im Formular **Neues Ticket** bestimmt *Im Namen von* den Einreicher; zugewiesen wird das Ticket damit nicht. **Bearbeiter** und **Beobachter** (Mitarbeiter oder Kontakte) wählen Sie dort ebenfalls. Kontakte können interne Tickets nicht beobachten.

Beim Anlegen eines Tickets formuliert der **Schreibassistent** unter der Beschreibung diese aus Betreff und Richtung oder überarbeitet Ihren Text; **Betreff vorschlagen** leitet den Betreff aus der Beschreibung ab.

Betreff und Beschreibung selbst eingereichter Tickets (auch für andere angelegter) ändern Sie mit dem Stift im Ticketkopf. Die Änderung wird im Verlauf vermerkt, eine E-Mail wird nicht gesendet.

**Passendes Issue/PR suchen** (im Bereich *GitHub*) lässt die KI Suchbegriffe bilden, durchsucht Ihre GitHub-Organisation und zeigt bis zu drei passende Issues oder Pull Requests mit Begründung; **Verknüpfen** übernimmt einen davon. Passt nichts, wird ein Repository für ein neues Issue vorgeschlagen, das Sie mit **Issue erstellen** anlegen.

**Repo vorschlagen** (im Bereich *GitHub*, vor dem Anlegen eines Issues) wählt anhand von Betreff, Beschreibung, Projekt und den bisher im Projekt verwendeten Repositories das passende aus. Das Issue wird erst mit **Issue erstellen** angelegt.

## 7. Tickets beobachten

Klicken Sie in der Seitenleiste auf **Beobachten**, um E-Mail-Updates für Tickets zu erhalten, die Ihnen nicht zugewiesen sind. Klicken Sie auf **Nicht mehr beobachten**, um diese zu stoppen. Die Schaltfläche wird ausgeblendet, wenn Sie bereits der Bearbeiter sind, da Sie automatisch alle Benachrichtigungen erhalten.

Kontakte können Tickets ihrer Projekte im Portal auch selbst beobachten. Beobachtende Kontakte erhalten jede sichtbare Nachricht per E-Mail, interne Notizen nie. Kontakte sehen nie Tickets anderer Kunden: Beobachter können nur der Einreicher und, wenn das Projekt seine Tickets teilt, die Kontakte dieses Projekts sein; andere werden nicht eingetragen, mit einem Hinweis.

---

## 8. Suche

Klicken Sie auf das Lupensymbol in der Navigationsleiste oder gehen Sie zu `/search`.

Sie können nach beliebigen Kombinationen filtern: Stichwort, Status, Bearbeiter, Datumsbereich und Projekt. Ergebnisse werden seitenweise angezeigt, und die URL spiegelt alle aktiven Filter wider – speichern oder teilen Sie sie beliebig.

---

## 9. E-Mail-Benachrichtigungen

| Ereignis | Wer erhält eine E-Mail |
|----------|------------------------|
| Ticket Ihnen zugewiesen | Sie |
| Neues Ticket | Die Verantwortlichen des Projekts; ohne Projekt oder ohne Verantwortliche alle aktiven Mitarbeiter |
| Kontakt antwortet | Bearbeiter; ohne Bearbeiter die Verantwortlichen des Projekts; gibt es keine, alle aktiven Mitarbeiter |
| Beobachtetes Ticket aktualisiert | Sie |
| Status geändert / Nachricht an Kontakt gesendet | Einreicher |

E-Mails an Mitarbeiter über Antworten von Kontakten, neue Nachrichten, Erwähnungen und neue Tickets enthalten den Text (beim neuen Ticket die Beschreibung). Interne Notizen sind darin als **intern** gekennzeichnet; leiten Sie solche E-Mails nicht an Kontakte weiter. Anhänge und Bilder werden nicht mitgeschickt, Sie sehen sie im Ticket.

---

## 10. Sprache

Klicken Sie auf die Sprachschaltfläche in der oberen Navigationsleiste, um zwischen **Englisch** und **Deutsch** zu wechseln. Die Einstellung wird pro Browser-Sitzung gespeichert.

---

## 11. Projektzuweisung

Jedes Ticket kann über die Seitenleiste einem **Projekt** zugewiesen werden. Alle Kontakte, die Mitglieder dieses Projekts sind, sehen das Ticket dann in ihrem Tab **Projekttickets**.

Wählen Sie ein Projekt aus dem Dropdown *Projekt* in der Seitenleiste und bestätigen Sie. Wählen Sie *— Kein Projekt —*, um die Zuweisung zu entfernen.

Die Seitenleiste zeigt „Sichtbar für alle Kontakte in **Projektname**", wenn ein Projekt gesetzt ist.

## Ticket anlegen

**Neues Ticket** führt zum Formular. Unter **Im Namen von** wählen Sie einen Kontakt oder tippen eine E-Mail-Adresse ein; leer heißt für Sie selbst. **Intern** verbirgt das Ticket vor Kontakten. Bei einem Ticket für jemand anderen entscheidet das Häkchen **Kontakt per E-Mail benachrichtigen**, ob eine Bestätigung verschickt wird.

## Welche Version läuft

Am Ende jeder Seite sehen Mitarbeiter, Manager und Admins die Version der Installation, zum Beispiel „Version 1.0.0 (4488eb3, 2026-12-21 14:05)“: die Release-Nummer, den Build und den Zeitpunkt, an dem sie auf den Server kam. Kontakte sehen sie nicht. Nennen Sie sie, wenn Sie ein Problem melden.

## Das Dashboard aktualisiert sich selbst

Das Dashboard prüft einmal pro Minute, ob sich in der aktuellen Ansicht etwas geändert hat (ein neues Ticket, ein geänderter Status, eine neue Nachricht). Neben den Filtern füllt sich ein kurzer Balken bis zur nächsten Prüfung (zeigt man darauf, steht dort „Aktualisiert vor 12 s“); während einer Prüfung dreht sich das kleine Symbol. Hat sich etwas geändert, werden die Liste, die Kennzahlen, die Projektliste und der Aktivitätsfeed ersetzt, ohne die Seite neu zu laden.

Solange Sie arbeiten, wird nichts ersetzt: Bei geöffnetem Menü oder Dialog und während Sie in ein Feld tippen, erscheint stattdessen die Leiste „Es gibt Änderungen. Aktualisieren“; die Seite aktualisiert sich von selbst, sobald Sie fertig sind (oder wenn Sie auf **Aktualisieren** klicken). In einem Tab im Hintergrund pausiert sie („Pausiert“) und prüft wieder, wenn Sie zurückkehren. Fehlt die Verbindung oder Ihre Anmeldung, steht dort „Keine Verbindung“; laden Sie die Seite dann neu.
