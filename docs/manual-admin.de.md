# Taskify – Admin-Handbuch

Admins haben vollen Zugriff auf alles, was Managern und Mitarbeitern zur Verfügung steht, sowie auf die hier beschriebenen Funktionen.

Die **Hilfe**-Seite ermöglicht das Wechseln zwischen allen vier Handbüchern (Mitarbeiter, Manager, Admin, Kontakte) über die Schaltflächengruppe oben rechts.

## Inhaltsverzeichnis

1. [Mitarbeiterverwaltung](#1-mitarbeiterverwaltung)
2. [Tickets löschen](#2-tickets-loschen)
3. [GitHub-Integration](#3-github-integration)
4. [MantisBT-Synchronisation](#4-mantisbt-synchronisation)
5. [E-Mail-Test](#5-e-mail-test)
6. [Systemtests](#6-systemtests)
7. [Umgebungsvariablen](#7-umgebungsvariablen)
8. [Eingehende E-Mails](#8-eingehende-e-mails)
9. [Notfallmaßnahmen](#9-notfallmasnahmen)

---

## 1. Mitarbeiterverwaltung

Gehen Sie zu **Admin → Mitarbeiter**.

### Mitarbeiter erstellen

Füllen Sie **Name**, **E-Mail** und **Passwort** aus und setzen Sie bei Bedarf den Haken bei *Admin-Rechte* oder *Manager-Rechte*. Klicken Sie auf **Erstellen**. Der Mitarbeiter kann sich sofort anmelden.

### Rollen

| Rolle | Kann |
|-------|------|
| Staff | Tickets bearbeiten |
| Manager | Tickets bearbeiten + Kontakte und Projekte verwalten + Staff bearbeiten |
| Admin | Vollzugriff inkl. Mitarbeiterverwaltung und Systemkonfiguration |

### KI-Funktionen je Mitarbeiter

Mit dem Schalter **KI** in der Mitarbeiterliste schalten Sie die KI-Funktionen für einzelne Mitarbeiter aus oder ein; neue Mitarbeiter haben sie, sofern Sie den Haken **KI-Funktionen** nicht entfernen. Ohne sie sieht der Mitarbeiter weder KI-Knöpfe noch KI-Vorgaben, und Anfragen werden abgelehnt. Der Schalter wirkt nur, solange `AI_ENABLED` eingeschaltet ist.

### Bearbeiten

Klicken Sie auf das Stift-Symbol, um Name, E-Mail oder Passwort eines Mitarbeiters zu ändern.

- Admins können jeden Mitarbeiter außer sich selbst bearbeiten.
- Manager können nur Staff-Mitarbeiter bearbeiten.
- Lassen Sie das Passwortfeld leer, um das aktuelle Passwort beizubehalten.
- Um eine Rolle zu ändern, verwenden Sie dasselbe Bearbeitungsformular und setzen oder entfernen Sie die Haken bei *Admin-Rechten* und *Manager-Rechten*. Die eigene Rolle kann nicht geändert werden. Das Entfernen der Admin-Rolle des letzten aktiven Admins ist gesperrt.

### Deaktivieren / Reaktivieren

Klicken Sie auf **Deaktivieren**, um eine Anmeldung zu sperren, ohne das Konto zu löschen. Der Verlauf und die Ticketzuweisungen des Mitarbeiters bleiben erhalten. Klicken Sie auf **Aktivieren**, um den Zugang wiederherzustellen.

Ein Admin kann weder das eigene Konto noch das eines anderen Admins deaktivieren.

### Löschen

Klicken Sie auf das Papierkorb-Symbol, um einen Mitarbeiter dauerhaft zu löschen. Dies kann nicht rückgängig gemacht werden. Der Mitarbeiter muss zuerst deaktiviert werden; das eigene Konto kann nicht gelöscht werden.

---

## 2. Tickets löschen

Öffnen Sie das Ticket und scrollen Sie zum Ende der Seitenleiste. Klicken Sie auf **Ticket löschen** und bestätigen Sie die Abfrage.

Das Löschen entfernt dauerhaft:
- Alle Nachrichten und internen Notizen
- Alle Dateianhänge (aus der Datenbank und vom Datenträger)
- Statusverlauf und Audit-Ereignisse
- Zuweisung und Beobachtungs-Abonnements

Diese Aktion kann nicht rückgängig gemacht werden. Der Einreicher wird nicht benachrichtigt.

---

## 3. GitHub-Integration

Mitarbeiter können sich mit **Mit GitHub anmelden** einloggen, wenn ihr GitHub-Konto verknüpft ist.

### Verknüpfen

Geben Sie auf der Mitarbeiterseite den GitHub-Benutzernamen in der Spalte *GitHub* ein und klicken Sie auf **Verknüpfen**. Die App ruft die GitHub-API auf, um den Benutzernamen zu verifizieren.

### Verknüpfung aufheben

Klicken Sie auf **✕** neben dem verknüpften Benutzernamen. Die Passwort-Anmeldung des Mitarbeiters ist davon nicht betroffen.

### Erforderliche Konfiguration

Setzen Sie folgende Umgebungsvariablen (siehe [Umgebungsvariablen](#7-umgebungsvariablen)):

| Variable | Beschreibung |
|----------|--------------|
| `GITHUB_CLIENT_ID` | Client-ID der OAuth-App aus GitHub |
| `GITHUB_CLIENT_SECRET` | Client-Secret der OAuth-App |

Erstellen Sie die OAuth-App unter *GitHub → Einstellungen → Entwicklereinstellungen → OAuth-Apps*. Setzen Sie die **Autorisierungs-Callback-URL** auf `https://<ihre-domain>/github/callback`.

---

## 4. MantisBT-Synchronisation

Gehen Sie zu **Admin → MantisBT Sync**, um Daten aus einer bestehenden MantisBT-Installation zu importieren.

### Funktionsweise

1. Geben Sie die **MySQL/MariaDB-Verbindungsdaten** Ihrer MantisBT-Datenbank ein und klicken Sie auf **Vorschau laden**.
2. Das Vorschau-Panel zeigt drei Tabs – **Projekte**, **Nutzer** und **Tickets** – jeweils mit Filtereingabe und Auswahlkästchen.
3. Wählen Sie die gewünschten Einträge aus und klicken Sie auf **Testlauf starten** (standardmäßig aktiviert), um zu prüfen was importiert würde, ohne etwas zu speichern.
4. Deaktivieren Sie **Testlauf** und klicken Sie auf **Sync starten**, um die Änderungen zu übernehmen.

### Rollenzuordnung

MantisBT-Zugriffsebenen werden wie folgt auf Taskify-Rollen abgebildet:

| MantisBT-Ebene | Taskify-Rolle |
|----------------|---------------|
| Betrachter / Melder / Aktualisierer | Kontakt |
| Entwickler | Mitarbeiter (Staff) |
| Projektleiter | Manager |

### Letzte Anmeldung

Die Vorschau zeigt je Nutzer, wann er sich zuletzt in MantisBT angemeldet hat, die aktiven zuerst. In MantisBT gesperrte Konten sind als *Gesperrt* markiert; *Alle* wählt sie nicht mit aus, und wenn Sie sie importieren, werden sie deaktiviert angelegt und nicht eingeladen. In Taskify selbst steht bei Mitarbeitern und Kontakten unter dem Status, wann das Konto zuletzt benutzt wurde.

### Tickets

Die Projekte der gewählten Tickets werden mit angelegt, auch in MantisBT deaktivierte. Im Zweifel gilt *intern*: Private Tickets werden interne Tickets (Kontakte sehen sie nicht und bekommen dazu keine E-Mails; am Ticket umschaltbar). Private Notizen, Notizen gelöschter Konten sowie *Schritte zur Reproduktion* und *Zusätzliche Informationen* werden interne Notizen. Die Mantis-Nummer steht am Ticket und ist suchbar. Importieren Sie Nutzer **vor oder mit** den Tickets, sonst fehlen Bearbeiter; ein zweiter Lauf trägt sie nicht nach. Autoren ohne Konto in Taskify werden in der Notiz genannt. Der Testlauf zählt auch, welche Anhänge gefunden werden; liegen Dateien in einem anderen Ordner, geben Sie ihn als Upload-Pfad an. Jedes Ticket wird einzeln gespeichert: Nach einem Abbruch setzt ein neuer Lauf mit den übrigen fort.

### Einladungen

Der Import verschickt **keine E-Mails**, solange das Häkchen **Einladungen verschicken** nicht gesetzt ist. Mit Häkchen erhalten neu angelegte Mitarbeiter und Manager sofort einen Link zum Setzen ihres Passworts; Kontakte werden beim Import nie angeschrieben; laden Sie sie gesammelt unter *Kontakte* ein: markieren (*Noch nicht Eingeladene markieren*) und **Ausgewählte einladen**. Wer schon eingeladen ist oder das Konto benutzt, wird dabei übersprungen; einen neuen Link schicken Sie einzeln über das Zurücksetzen des Passworts. Später laden Sie einzelne Personen unter *Admin → Mitarbeiter* bzw. *Kontakte* über das Zurücksetzen des Passworts ein. Beachten Sie: Auch nicht eingeladene Mitarbeiter sind aktiv und erhalten Benachrichtigungen, etwa über neue Tickets ohne Projekt. Deaktivieren Sie Konten, die das nicht sollen.

### Projektverwaltung

- MantisBT-Projekte werden als Taskify-**Projekte** importiert.
- Projekte, die in Taskify bereits existieren (Abgleich per Name), werden mit dem Badge *Bereits vorhanden* markiert und standardmäßig abgewählt – nur neue Projekte sind vorausgewählt.
- Kontakte werden anhand ihrer MantisBT-Projektmitgliedschaften den neu erstellten Projekten zugewiesen. Mitgliedschaften für bereits vorhandene Projekte bleiben unverändert.

### Ticket-Zuordnung

| MantisBT-Status | Taskify-Status |
|-----------------|----------------|
| Neu / Feedback / Bestätigt / Anerkannt | Offen |
| Zugewiesen | In Bearbeitung |
| Gelöst | Gelöst |
| Geschlossen | Geschlossen |

Bereits importierte Tickets (erkennbar am `[mantis:ID]`-Tag im internen Titel) werden übersprungen.

### Testlauf

Das Kontrollkästchen **Testlauf** ist standardmäßig aktiviert. Im Testlauf werden alle Änderungen berechnet, aber nicht in der Datenbank gespeichert, und es werden keine Einrichtungs-E-Mails an neue Nutzer verschickt. Die Ergebnismeldung zeigt, was *passiert wäre*.

### Erforderliche Konfiguration

Die MantisBT-Datenbankverbindung kann über Umgebungsvariablen vorausgefüllt werden:

| Variable | Beschreibung |
|----------|--------------|
| `MANTIS_DB_HOST` | MySQL/MariaDB-Hostname |
| `MANTIS_DB_PORT` | Port (Standard: `3306`) |
| `MANTIS_DB_NAME` | Datenbankname (Standard: `bugtracker`) |
| `MANTIS_DB_USER` | Datenbankbenutzername |
| `MANTIS_DB_PASS` | Datenbankpasswort |
| `MANTIS_TABLE_PREFIX` | Tabellenpräfix (Standard: `mantis_`) |

---

## 5. E-Mail-Test

Gehen Sie zu **Admin → E-Mail-Test**, um eine Test-E-Mail an eine beliebige Adresse zu senden. Damit können Sie überprüfen, ob Ihre SMTP-Konfiguration funktioniert.

Das Ergebnis zeigt, ob die Nachricht vom Server akzeptiert wurde. Prüfen Sie den Posteingang (und Spam-Ordner) des Empfängers zur Bestätigung.

---

## 6. Systemtests

Gehen Sie zu **Admin → Systemtests**, um eine vollständige Zustandsprüfung der Anwendung durchzuführen.

Tests sind in zwei Kategorien unterteilt:

**Infrastrukturprüfungen** — schreibgeschützt, jederzeit sicher durchführbar (die Kategorie *Konfiguration* enthält die installierte **Version**; die Versionsnummer steht in der Datei `VERSION`, die Build-Angaben schreibt `deploy.sh`):
- Datenbankverbindung
- Konfigurationsvollständigkeit (geheimer Schlüssel, Upload-Ordner, App-Name, öffentlicher Ticket-Modus)
- E-Mail-Konfiguration und SMTP-Verbindung
- Konfiguration eingehender E-Mails und Thread-Zustand
- GitHub-OAuth-Konfiguration und API-Erreichbarkeit

**Funktionale Tests** — erstellen und löschen sofort echte Datenbankeinträge:
- Ticket CRUD, Statusübergänge, Antworten, Zuweisung, Beobachten
- Mitarbeiter erstellen, Passwort ändern, Aktivierung umschalten
- Kontakt anlegen, Gruppenzugehörigkeit, Aktivierung umschalten

Testdatensätze verwenden die reservierte Domain `@taskify-test.invalid` und werden zu Beginn jedes Durchlaufs bereinigt.

Ergebnisse zeigen **Bestanden**, **Fehlgeschlagen**, **Warnung** oder **Info**. Klicken Sie auf das Pfeilsymbol einer Zeile, um das Schritt-für-Schritt-Protokoll anzuzeigen.

---

## 7. Umgebungsvariablen

Die gesamte Konfiguration erfolgt über Umgebungsvariablen (oder eine `.env`-Datei im Projektstamm).

| Variable | Standard | Beschreibung |
|----------|----------|--------------|
| `SECRET_KEY` | unsicherer Standard | Flask-Sitzungs-Signaturschlüssel — **muss in der Produktion geändert werden** |
| `DATABASE_URL` | `sqlite:///taskify.db` | SQLAlchemy-Verbindungsstring |
| `UPLOAD_FOLDER` | `uploads/` | Verzeichnis für Ticket-Anhänge |
| `APP_NAME` | `Taskify` | Wird in der Oberfläche und in E-Mails angezeigt |
| `PUBLIC_TICKETS` | `false` | Auf `true` setzen, um anonyme Ticketeinreichung zu erlauben |
| `PRIVACY_URL` | — | Link (`https://…`) zu Ihrer Datenschutzerklärung; wird in der Fußzeile und unter dem Formular angezeigt. Leer: kein Link. Der Systemtest *Configuration / Privacy policy* prüft die Angabe |
| `MAIL_SERVER` | — | SMTP-Hostname |
| `MAIL_PORT` | `587` | SMTP-Port |
| `MAIL_USE_TLS` | `true` | STARTTLS aktivieren |
| `MAIL_USE_SSL` | `false` | SMTP_SSL aktivieren (Alternative zu TLS) |
| `MAIL_USERNAME` | — | SMTP-Authentifizierungsbenutzername |
| `MAIL_PASSWORD` | — | SMTP-Authentifizierungspasswort |
| `MAIL_DEFAULT_SENDER` | — | Absenderadresse für ausgehende E-Mails; auch `Name <Adresse>` ist möglich |
| `MAIL_SENDER_NAME` | Wert von `APP_NAME` | Absendername, den Empfänger sehen; hat Vorrang vor einem Namen in `MAIL_DEFAULT_SENDER`. Mails mit der Antwort eines Mitarbeiters zeigen `Mitarbeitername (Name)`; die Adresse bleibt gleich |
| `MAIL_SUPPRESS_SEND` | `true` | Auf `false` setzen, um echten E-Mail-Versand zu aktivieren |
| `MAIL_SENT_COPY` | `true` | Antworten von Mitarbeitern zusätzlich unter „Gesendete Elemente“ des `GRAPH_MAILBOX` ablegen (Berechtigung `Mail.ReadWrite`) |
| `NEW_TICKET_NOTIFY` | — | Adressen (durch Komma getrennt), die über jedes per Webformular angelegte Ticket benachrichtigt werden; auch das Support-Postfach ist möglich, die Mail bleibt dort ungelesen und erzeugt kein Ticket. Per Mail eingegangene Tickets werden nicht gemeldet |
| `GITHUB_CLIENT_ID` | — | GitHub-OAuth-App-Client-ID |
| `GITHUB_CLIENT_SECRET` | — | GitHub-OAuth-App-Client-Secret |
| `IMAP_HOST` | — | IMAP-Server für eingehende E-Mails |
| `IMAP_PORT` | `993` | IMAP-Port |
| `IMAP_USER` | — | IMAP-Anmeldebenutzername |
| `IMAP_PASSWORD` | — | IMAP-Anmeldepasswort |
| `IMAP_FOLDER` | `INBOX` | Abzurufendes Postfach |
| `IMAP_INTERVAL` | `60` | Abrufintervall in Sekunden |

Nach dem Ändern von Umgebungsvariablen muss die Anwendung neu gestartet werden.

---

## 8. Eingehende E-Mails

Bei entsprechender Konfiguration fragt Taskify ein IMAP-Postfach ab und leitet Antworten automatisch an das richtige Ticket weiter.

### Funktionsweise

1. Jede ausgehende E-Mail an einen Einreicher enthält eine Antwort-Adresse mit dem Ticket-Token.
2. Der Hintergrund-Thread fragt das IMAP-Postfach alle `IMAP_INTERVAL` Sekunden ab.
3. Passende Antworten werden als Nachricht des Kontakts an das Ticket angehängt.
4. Nicht passende E-Mails werden im Postfach belassen (nicht gelöscht).

### Einrichtung

1. Erstellen Sie ein dediziertes Postfach für Taskify (z. B. `support@example.com`).
2. Setzen Sie die IMAP-Umgebungsvariablen aus der obigen Tabelle.
3. Setzen Sie `MAIL_DEFAULT_SENDER` auf dieselbe Adresse, damit Antworten im richtigen Postfach ankommen.
4. Starten Sie die App neu. Die Systemtests zeigen, ob der IMAP-Thread läuft und sich authentifizieren kann.

### Leerzeilen

Texte werden so angezeigt wie im Editor getippt: kein Abstand zwischen den Zeilen, Leerzeilen wie geschrieben. Früher aus Mails oder MantisBT importierte Einträge müssen einmalig umgestellt werden (vorher die Datenbank sichern):

```bash
flask --app app add-empty-lines          # Vorschau
flask --app app add-empty-lines --apply  # umstellen
```

### Thread-Zustand

Der Thread für eingehende E-Mails wird auf der Seite **Systemtests** unter *Eingehende E-Mails* angezeigt. Wenn er als *nicht aktiv* angezeigt wird, überprüfen Sie die IMAP-Zugangsdaten und starten Sie die App neu.

---

## 9. Notfallmaßnahmen

### Admin gesperrt / Passwort vergessen

Wenn sich kein Admin anmelden kann, setzen Sie ein Passwort direkt in der Datenbank zurück:

```bash
python - <<'EOF'
from app import app, db
from models import Employee
from werkzeug.security import generate_password_hash

with app.app_context():
    emp = Employee.query.filter_by(email='admin@example.com').first()
    emp.password_hash = generate_password_hash('NeuesPasswort1!')
    db.session.commit()
    print('Fertig')
EOF
```

Ersetzen Sie E-Mail und Passwort nach Bedarf.

### Passwort eines Kontakts zurücksetzen

Öffnen Sie das Formular zum Bearbeiten des Kontakts auf der Seite **Kontakte** (Admin oder Manager), geben Sie ein neues Passwort ein und klicken Sie auf **Speichern**. Lassen Sie das Passwortfeld leer, um das aktuelle Passwort beizubehalten.

### Datenbank- und Anhänge-Backup

Verwenden Sie `backup.sh` im Projektstamm. Das Skript erstellt eine Hot-Backup-Kopie der Datenbank (kein Downtime erforderlich) und ein komprimiertes Archiv aller hochgeladenen Dateien. Ältere Backups werden automatisch gelöscht.

```bash
# Manuell ausführen
/opt/taskify/backup.sh -d /var/backups/taskify -v

# Als Cron-Job (täglich um 02:00)
0 2 * * * /opt/taskify/backup.sh -d /var/backups/taskify >> /var/log/taskify/backup.log 2>&1
```

Optionen: `-d DIR` Zielverzeichnis, `-k TAGE` Aufbewahrungsdauer (Standard: 14), `-v` ausführliche Ausgabe.

**Wiederherstellen:**

Führen Sie `restore.sh` ohne Argumente aus, um ein interaktives Auswahlmenü zu erhalten. Vor dem Überschreiben erstellt das Skript automatisch einen Sicherheits-Snapshot des aktuellen Zustands.

```bash
# Interaktiv — Backup aus nummerierter Liste auswählen
/opt/taskify/restore.sh -d /var/backups/taskify

# Neuestes Backup ohne Rückfragen wiederherstellen
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -y

# Vorschau ohne Änderungen (Dry Run)
/opt/taskify/restore.sh -d /var/backups/taskify -t latest -n
```

### Anhänge bereinigen

Hochgeladene Dateien werden in `UPLOAD_FOLDER/<ticket_id>/` gespeichert. Beim Löschen eines Tickets über die Admin-Oberfläche wird der zugehörige Upload-Ordner automatisch entfernt. Um Speicherplatz durch anderweitig verwaiste Ordner freizugeben, löschen Sie diese manuell, nachdem Sie bestätigt haben, dass die entsprechenden Tickets nicht mehr existieren.

---

## KI-Funktionen mit AWS Bedrock

Die KI-Knöpfe (Briefing, Antwortvorschlag, Titelvorschlag) nutzen standardmäßig ein lokales Ollama-Modell, alternativ jedes Amazon-Bedrock-Modell, das die Converse-API mit Streaming und System-Prompts unterstützt.

1. Stellen Sie sicher, dass das Modell für Ihr Konto in der gewählten Region verfügbar ist (Bedrock-Konsole). Kopieren Sie die Modell-ID bzw. die ID eines Inference-Profils, falls das Modell eines verlangt.
2. Ergänzen Sie die `.env` und starten Sie die App neu:

```ini
AI_ENABLED=true
AI_PROVIDER=bedrock
BEDROCK_REGION=eu-central-1
BEDROCK_MODEL_ID=eu.anthropic.claude-haiku-5-5
```

**Claude 5.5 in Frankfurt:** Verwenden Sie ein Inference-Profil, etwa `eu.anthropic.claude-haiku-5-5` oder `eu.anthropic.claude-opus-5-5`; die reine Modell-ID funktioniert in `eu-central-1` nicht. Das EU-Profil verteilt Anfragen auf Regionen innerhalb der EU, `global.…` weltweit. Lassen Sie `BEDROCK_TEMPERATURE` leer. Optional steuert `BEDROCK_EFFORT` (`low` bis `max`), wie ausgiebig das Modell nachdenkt; `low` antwortet schneller und günstiger. `BEDROCK_MAX_TOKENS` (Standard 16000) begrenzt Nachdenken und Antwort zusammen. Setzen Sie `AI_TIMEOUT=110`.

3. Geben Sie der App Zugangsdaten. Auf EC2 hängen Sie der Instanz eine IAM-Rolle an; alternativ setzen Sie `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY` oder einen Bedrock-API-Schlüssel in `AWS_BEARER_TOKEN_BEDROCK`. Eine minimale Richtlinie:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": "bedrock:InvokeModelWithResponseStream",
    "Resource": [
      "arn:aws:bedrock:*::foundation-model/*",
      "arn:aws:bedrock:*:*:inference-profile/*"
    ]
  }]
}
```

Schränken Sie die Ressourcen auf die tatsächlich genutzten Modelle ein.

Meldet ein Knopf einen Fehler, stehen die Einzelheiten im Server-Log (`journalctl -u taskify`). Betreff, Beschreibung und Nachrichten eines Tickets, **auch interne Notizen**, werden an AWS gesendet. Ein Inference-Profil kann sie in anderen Regionen als der eingestellten verarbeiten.

---

## Datenbank

Ohne Einstellung nutzt Taskify SQLite (`instance/taskify.db`). Stattdessen kann es einen Datenbankserver verwenden, mit eigener Datenbank oder **gemeinsam mit einer anderen Anwendung** wie MantisBT. Eingestellt wird das in der `.env`; die `TASKIFY_DB_*`-Werte sind unabhängig von `MANTIS_DB_*`, die nur dem Mantis-Import dienen.

```ini
TASKIFY_DB_TYPE=mariadb
TASKIFY_DB_HOST=dbserver
TASKIFY_DB_PORT=3306
TASKIFY_DB_NAME=bugtracker
TASKIFY_DB_USER=taskify
TASKIFY_DB_PASS=geheim
TASKIFY_TABLE_PREFIX=taskify_
```

- **Präfix:** steht auf einem Server vor allen Taskify-Tabellen; SQLite verwendet keines (Kleinbuchstaben, Ziffern, `_`) und muss sich vom Mantis-Präfix unterscheiden. Wird es später geändert, beginnt Taskify mit neuen, leeren Tabellen.
- **Rechte:** Geben Sie Taskify einen eigenen Datenbankbenutzer. In einer gemeinsamen Datenbank möglichst nur mit Rechten auf die Taskify-Tabellen; er muss seine Tabellen anlegen und ändern dürfen.
- **Vorrang:** Ist `DATABASE_URL` gesetzt, gilt sie statt `TASKIFY_DB_*`.
- **PostgreSQL** benötigt zusätzlich das Paket `psycopg2-binary`; ein Datenimport dorthin wird nicht unterstützt.

### Zwischen SQLite und Datenbankserver umschalten

Eine Zeile in der `.env` entscheidet; Server-Einstellungen und Präfix können stehen bleiben:

```ini
TASKIFY_DB_TYPE=sqlite       # lokale Datei (instance/taskify.db bzw. TASKIFY_SQLITE_PATH)
# TASKIFY_DB_TYPE=mariadb    # Datenbankserver
```

`DATABASE_URL` darf nicht gesetzt sein, sonst hat sie Vorrang. Danach den Dienst neu starten. **Die Daten wandern nicht mit:** Jede Datenbank behält ihren eigenen Stand. Um den aktuellen Stand mitzunehmen, *vor* dem Umstellen exportieren und *danach* importieren:

```bash
sudo systemctl stop taskify
.venv/bin/python dbtool.py export wechsel.sqlite3             # aus der bisherigen Datenbank
# jetzt TASKIFY_DB_TYPE in der .env ändern
.venv/bin/python dbtool.py info                               # neues Ziel?
.venv/bin/python dbtool.py import wechsel.sqlite3 --replace   # überschreibt das Ziel
sudo systemctl start taskify
rm wechsel.sqlite3                                            # enthält alle Daten
```

Hochgeladene Dateien nutzen beide gemeinsam; sie sind davon nicht betroffen. Arbeiten Sie nicht in einem veralteten Stand der anderen Datenbank weiter, sonst passen Ticketnummern und Dateien nicht mehr zusammen.

### Vorhandene Daten übernehmen

Dienst stoppen, die alte SQLite-Datei behalten, `.env` einrichten, dann:

```bash
.venv/bin/python dbtool.py info                          # welche Datenbank ist eingestellt?
.venv/bin/python dbtool.py import instance/taskify.db    # SQLite -> eingestellte Datenbank
```

Der Import verweigert eine Datenbank, die schon Taskify-Daten enthält; `--replace` überschreibt sie. Er läuft in einer Transaktion. Hochgeladene Dateien bleiben, wo sie sind. `dbtool.py export DATEI` schreibt die eingestellte Datenbank in eine neue SQLite-Datei, womit auch der Weg zurück zum lokalen Betrieb offen ist.

### Sicherung und Wiederherstellung

`backup.sh` und `restore.sh` lesen dieselbe Konfiguration. Bei einem Datenbankserver schreiben und lesen sie SQLite-Dateien, die **nur die Taskify-Tabellen** enthalten; eine Wiederherstellung lässt Tabellen anderer Anwendungen unberührt. Die Sicherung der gesamten gemeinsamen Datenbank bleibt Aufgabe der Serveradministration.

## Alte Mantis-Links umleiten (Apache)

Damit Links wie `https://mantis.pubengine.de/view.php?id=00075` beim importierten Ticket ankommen, gehört auf dem Mantis-Server Folgendes in den VirtualHost von `mantis.pubengine.de` oder in die `.htaccess` im Mantis-Verzeichnis, dort **vor** vorhandene Regeln:

```apache
RewriteEngine On
RewriteCond %{QUERY_STRING} (?:^|&)id=0*(\d+)
RewriteRule ^/?view\.php$ https://taskify.pubengine.de/mantis-tickets/%1? [R=302,L]
```

Voraussetzungen: `mod_rewrite` ist aktiv (`sudo a2enmod rewrite`); für die `.htaccess` muss `AllowOverride` sie zulassen. Danach Apache neu laden (`sudo systemctl reload apache2`). Taskify muss vorher mit dem Pfad `/mantis-tickets/` ausgeliefert sein.

Prüfen: `curl -sI "https://mantis.pubengine.de/view.php?id=00075"` zeigt `302` und als `Location` die Adresse `https://taskify.pubengine.de/mantis-tickets/75`.

## Projekt nach Mail-Domain

Beim Anlegen eines Kontakts und bei **Neues Ticket** wird das Projekt vorausgewählt, wenn alle Kontakte der Domain in genau demselben Projekt sind (nicht bei Freemail-Anbietern und der eigenen Domain). Unter *Admin → Mail-Domains* können Sie einer Domain ein Projekt geben: Dann landen auch eingehende Mails von Absendern ohne Projekt darin. Beachten Sie, dass eine dort eingetragene Domain Tickets auch ohne Konto eröffnen darf.
