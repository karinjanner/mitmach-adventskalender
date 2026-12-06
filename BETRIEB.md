# Betrieb und Mailversand

## Hosting vorbereiten

Du brauchst einen Dienst oder eigenen Server für eine Python-Webanwendung, eine Adresse mit HTTPS und ein beschreibbares **dauerhaftes** Datenverzeichnis. Die Anwendung läuft mit Python 3.12 oder neuer und verwendet SQLite. Die Datei `kalender.sqlite3` enthält Kalenderdaten, Bilder, Entwürfe und private Einreichungen. `ADVENT_DATA_DIR` gibt den Speicherordner an. Er muss außerhalb eines öffentlich ausgelieferten Ordners liegen und bei Neustarts erhalten bleiben. Verwende pro Kalender eine Instanz mit einer eigenen Datenbank auf lokalem oder vom Hoster ausdrücklich für SQLite geeignetem persistentem Speicher.

GitHub liefert die Dateien. Für den laufenden Kalender brauchst du zusätzlich den Python-Webserver. GitHub Pages ist für statische Webseiten vorgesehen. [GitHub Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/what-is-github-pages)

- **Eigener Linux-Server.** Verwende einen WSGI-Server wie Gunicorn. Lass einen vorgeschalteten Webserver HTTPS und die Weiterleitung an Gunicorn auf `127.0.0.1` übernehmen. Der einmalige lokale Start mit `python3 kalender.py` dient der Vorschau an deinem Rechner. [Gunicorn Quickstart](https://gunicorn.org/quickstart/), [Python zum lokalen WSGI-Testserver](https://docs.python.org/3.12/library/wsgiref.html)
- **Betreutes Python-Hosting.** Prüfe zuerst, ob der Tarif dauerhaftes Speichern, HTTPS, einen Startbefehl und einen einmaligen Shellzugriff für das Pflegepasswort bietet. Render ist ein Beispiel für Hosting mit persistentem Datenträger im bezahlten Webdienst. Setze dort `ADVENT_DATA_DIR` auf den Mount-Pfad vom Anbieter. Die Datenbank liegt damit auch nach einem Neustart im selben Ordner. [Render Persistent Disks](https://render.com/docs/disks)

## Start auf einem Python-Host mit Shell

1. Entpacke die Kalenderdateien oder verwende deine eigene GitHub-Kopie und öffne die Shell im Ordner mit `kalender.py`.
2. Lege `ADVENT_DATA_DIR` im Webdienst und auch für den einmaligen Shellbefehl auf dasselbe beschreibbare dauerhafte Datenverzeichnis fest. Verwende darauf ein eigenes Dienstkonto. Initialisiere die Datenbank in der Shell des laufenden Dienstes oder auf dem Server durch `python3 kalender.py --einrichten`. Die Eingabe des Passworts ist unsichtbar. Bis zur Einrichtung zeigt der Webdienst eine Vorbereitungsseite. Derselbe Befehl ersetzt später das Pflegepasswort und beendet die aktiven Pflegesitzungen.
3. Installiere auf einem Linux-Host die Vorlagenabhängigkeit und einen unterstützten Gunicorn-Stand in der Python-Umgebung des Dienstes (`python3 -m pip install -r requirements.txt gunicorn`). Starter für einen eigenen Reverse Proxy ist `gunicorn --bind 127.0.0.1:8000 --workers 2 'kalender:create_app()'`. Bei einem betreuten Dienst verwendest du dessen vorgegebene Bind-Adresse und Port, beispielsweise `gunicorn --bind "0.0.0.0:$PORT" --workers 2 'kalender:create_app()'`, und dessen HTTPS-Eingang. Der Prozess braucht nur Python, eigene Datenablage und bei Bedarf ausgehendes SMTP. [Gunicorn Deployment](https://gunicorn.org/deploy/)
4. Öffne die HTTPS-Adresse. An `/pflege` kannst du dich anmelden. Prüfe Einrichtung und Freigabe mit einem erfundenen Testbeitrag, starte den Dienst kontrolliert neu und kontrolliere, ob die Änderungen wieder erscheinen. Sicherung und Wiederherstellung vor echten Einreichungen erproben. Belasse den Kalender bis zur Freigabe in der vorgegebenen geschlossenen Einstellung.

Die Anwendung zählt Anmelde- und Einreichungsversuche pro Verbindungsadresse. Bei vorgeschaltetem Proxy kann das eine gemeinsame Adresse für mehrere Personen sein. Verwende für den öffentlichen Betrieb ergänzende Begrenzungen an einem vertrauenswürdigen Proxy oder beim Hoster und prüfe den Ablauf aus zwei getrennten Netzen. Host, Region und Datenzugriff wählst du passend zu deinem Einsatz. Lege fest, wann du private Einreichungen und Kontaktangaben aus dem Posteingang und aus Sicherungen löschst.

## Optional E-Mail anschließen

Ohne Versand bleibt der gesamte Ablauf verfügbar. Die Einreichung landet zuerst in der Datenbank. Die redaktionelle Benachrichtigung enthält nur einen allgemeinen Hinweis. Kontaktdaten und Beitragsinhalt bleiben in der Anwendung.

1. **Ausgeschaltet.** Standard ist `ADVENT_MAIL=off`. Schicke eine erfundene Einreichung ab und suche sie im Posteingang.
2. **Probelauf.** Setze im Test-Webdienst `ADVENT_MAIL=probe` oder starte lokal `python3 kalender.py --demo`. **Benachrichtigung testen** zeigt „Probelauf“. Der Posteingang zeigt diesen Status je Einreichung.
3. **Echter Test.** Setze beim Hosting `ADVENT_MAIL=smtp`. Trage die SMTP-Daten deines eigenen Anbieters als Umgebungsvariablen oder Secrets ein. Verwende einen autorisierten Absender und zunächst eine Testadresse, die du selbst kontrollierst. Nach dem Neustart löst **Benachrichtigung testen** eine neutrale Nachricht aus. Prüfe Eingang und Spam-Ordner. SMTP-Annahme ist der bestätigte Übergabepunkt. Behalte den Posteingang im Kalender im Blick.

SMTP-Einstellungen des Webdienstes:

- `ADVENT_SMTP_HOST` und optional `ADVENT_SMTP_PORT` aus dem Anbieterkonto.
- `ADVENT_SMTP_TLS` ist `starttls` mit Standardport 587 oder `ssl` mit Standardport 465. Der Hoster muss Verbindungen zu diesem SMTP-Port zulassen.
- `ADVENT_SMTP_USER` und `ADVENT_SMTP_PASSWORD` gemeinsam setzen, falls der SMTP-Anbieter eine Anmeldung erfordert.
- `ADVENT_MAIL_FROM` für die beim Dienst autorisierte Absenderadresse und `ADVENT_MAIL_TO` für den redaktionellen Posteingang.

Zum Wechsel eines SMTP-Anbieters tauschst du nur diese Werte am Webdienst aus. Ein Versanddienst mit eigener HTTPS-API lässt sich über einen weiteren Versandadapter anbinden. Bleibt ein Versand unerreichbar oder unbestätigt, bleibt der Beitrag im Posteingang. Automatisches Wiederholen ist deaktiviert, damit ein unklarer Versand keine zweite Nachricht auslöst. [Python SMTP und TLS](https://docs.python.org/3.12/library/smtplib.html)

## Sicherung und neue Saison

Sichere die SQLite-Datenbank getrennt vom GitHub-Repository. Nutze dafür bei laufendem Betrieb die SQLite-Sicherungsfunktion oder halte den Dienst für eine Dateikopie an. Behandle Sicherungen wie private Einreichungsdaten. Teste eine Rücksicherung in einer getrennten, geschlossenen Instanz. Für eine neue Saison kannst du die Vorlagendateien wiederverwenden und ein neues Datenverzeichnis mit neuem Pflegepasswort anlegen.

## Persönliche Zugänge und redaktionelle Rückmeldungen

Für echte Einladungslinks braucht der Webdienst `ADVENT_ORIGIN` mit der eigenen öffentlichen HTTPS-Adresse, zum Beispiel `https://kalender.example.org`, und den beschriebenen SMTP-Zugang. Die Links sind einmalig und 30 Minuten gültig. Beitragsgebende verwenden bei der nächsten Anmeldung dieselbe E-Mail-Adresse. Ein zusätzliches Passwort ist freiwillig. Wenn du auch den Pflegezugang per Mail anbieten möchtest, setze `ADVENT_ADMIN_EMAIL` auf die dafür vorgesehene Adresse. Der Pflegezugang per bei der Einrichtung gesetztem Passwort bleibt verfügbar. Im lokalen Probelauf stellt der Demokalender Einladungslinks direkt im Browser bereit.

Die redaktionelle Entscheidung zeigt vor dem Bestätigen eine Vorschau mit Empfänger, Datum und Text. Eine Änderung am Beitrag oder Öffnungstag erfordert bei veralteter Vorschau erneutes Prüfen. Eine bereits veröffentlichte Fassung bleibt bei Korrekturbitten wirksam. Wenn du einen Tag verschiebst oder tauschst, kannst du die Person anschließend gezielt benachrichtigen. Ein unbestätigter Transport bleibt in der Verwaltung sichtbar. Prüfe bei unklarem Versand dein Postfach und den Anbieterstatus vor einem erneuten Versandversuch.

## Private Bilder und Dateien

Installiere `requirements.txt` in der Python-Umgebung des Webdienstes. Bei Beitragsbildern prüft Pillow das Format, begrenzt die Ausgabe auf 2.400 Pixel und schreibt ein WebP ohne die Metadaten des Originals. JPG, PNG und WebP sind als Bild zulässig. Du kannst eine PDF-, PNG- oder JPG-Datei bis 25 MB zum Beitrag hinzufügen oder eine HTTPS-Adresse verlinken. Text- und Bildbeiträge können für sich stehen. Der Webserver und der vorgeschaltete Proxy müssen das Formular mit Bild und Datei zulassen. Plane dafür mindestens 35 MB pro zulässiger Anfrage ein und prüfe einen Upload am Hostingziel. Externe Links bleiben unter Kontrolle des jeweiligen Website-Betreibers. [Pillow-Dokumentation](https://pillow.readthedocs.io/en/stable/reference/Image.html)

## Kalender in eine Website einbetten

Speichere unter **Website für Einbettung** den HTTPS-Ursprung deiner Website, etwa `https://community.example.org`. Setze danach dieses Beispiel in einen HTML-Block, etwa in WordPress. Ersetze die Kalenderadresse durch deine eigene.

```html
<iframe title="Mitmach-Adventskalender" src="https://kalender.example.org/einbettung"
        width="100%" height="900" loading="lazy"></iframe>
```

Die freigeschaltete Website darf die öffentliche Übersicht einbetten. Teilnahme, persönliche Zugänge und Pflege laufen auf der Kalenderadresse. Prüfe die Einbettung und ihre Höhe auf deiner tatsächlichen Website.

## Advent-Mails, Newsletter und Statistik

Advent-Mails und Newsletter sind getrennte freiwillige Anmeldungen. Du kannst die eingebaute Anmeldung mit Bestätigungslink nutzen und die bestätigten Adressen samt Abmeldelinks je Mailart im Pflegebereich exportieren. Übernimm Abmeldungen vor dem nächsten Versand. Für eine unmittelbare Verwaltung im eigenen Versanddienst trage dessen separate Anmeldeformulare als HTTPS-Links in der Einrichtung ein. Der laufende Versand von Newslettern oder täglichen Erinnerungen wird im eigenen Versanddienst eingerichtet.

Die optionale Statistik speichert nach Zustimmung gezählte Aktionen und eine abgeleitete Browserkennung im Kalender. Sie zählt Klicks auf Links und Downloads. Statistikereignisse enthalten Türchennummer und Ereignistyp. In der Redaktion siehst du Ereignisse und Browser je Türchen. Besucher können die Statistik im Fußbereich wieder abschalten. Die Pflege kann die gespeicherte Statistik zurücksetzen. Die Testvorschau und geschützte Bearbeitung werden nicht mitgezählt.

## Beschreibungshilfe

Im Pflegebereich kannst du einen Beschreibungsauftrag aus Titel, Zielgruppe, Nutzen, Inhalt, Format und Zugangsbedingungen ansehen. Für einen optionalen Formulierungsvorschlag setzt du `ADVENT_AI_ENDPOINT` auf einen HTTPS-Endpunkt für Chat Completions, `ADVENT_AI_MODEL` auf ein Modell des Anbieters und `ADVENT_AI_TOKEN` auf deinen Schlüssel. Die App sendet erst nach dem Klick auf **Beschreibungsentwurf erstellen** die angezeigten Sachangaben. Der Formulierungsvorschlag verwendet nur diese Felder. Kontakt, Dateien und Beitragslinks bleiben in der Anwendung. Übernimm einen Vorschlag erst nach Sichtprüfung in den Entwurf. [Chat-Completions-Schnittstelle](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)
