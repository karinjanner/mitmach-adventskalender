# Mitmach-Adventskalender

Richte einen Adventskalender für deine Community ein. Hinter den 24 Türchen ist Platz für deine Community, etwa für einen Gruß, eine Idee, ein Bild, eine Geschichte, eine kleine Aktion oder eine Datei. Beitragsgebende können ein eigenes Türchen vorbereiten. Die Redaktion prüft die gewünschte Fassung und bestimmt, wann sie sichtbar wird.

## Beispielkalender starten

Du brauchst Python 3.12 oder neuer. Öffne ein Terminal im Ordner mit `kalender.py`. Die einmalige Installation richtet die Bildverarbeitung ein. [Python herunterladen](https://www.python.org/downloads/)

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python kalender.py --demo
```

Unter Windows ersetzt du den ersten Befehl durch `py -3.12 -m venv .venv` und verwendest danach `.venv\Scripts\python.exe`. Falls dir Python mehrere Versionen anzeigt, verwende für den ersten Befehl gezielt `python3.12`. Sollte Windows die Kalenderzeitzone nicht kennen, installiere `tzdata` in der virtuellen Umgebung.

Beim ersten Start legst du ein Pflegepasswort mit mindestens 14 Zeichen fest. Die Eingabe bleibt unsichtbar. Öffne `http://127.0.0.1:8765/` im Browser und `http://127.0.0.1:8765/pflege` für die Redaktion. Der Beispielkalender simuliert den 5. Dezember und verschickt keine Mails. Mit **Strg+C** beendest du ihn. Wieder öffnen kannst du ihn mit dem letzten Befehl. In diesem Modus bitte erfundene Angaben verwenden.

### Einen Durchgang ausprobieren

1. Öffne Türchen 5 per Klick oder Tastatur und tippe das Bild für die Karte an. Blättere zu einem früheren Türchen. Der direkte Türchenlink funktioniert ebenfalls.
2. Gehe auf **Beitrag einreichen → Einladungslink oder Anmeldung**. Verwende etwa `probe@example.org`, öffne den **Einladungslink im Probelauf** und bestätige den Zugang. Wähle einen freien Tag ab dem 6. Dezember. Gib deinem Beitrag einen Titel und schreibe zum Beispiel einen kurzen Gruß. Text, Bild, Datei oder Link können jeweils allein stehen. Ein öffentlich angezeigter Name ist freiwillig. Bestätige Regeln und Rechte und klicke **Feste Prüffassung einreichen**.
3. Öffne den Pflegebereich in einem zweiten Browserfenster. Unter **Beiträge** steht die eingereichte Fassung. Du kannst einen Korrekturhinweis hinterlassen oder den Beitrag prüfen und die Freigabe bestätigen. Weitere Prüfpunkte erscheinen für enthaltene Links, Dateien und zusätzliche Bedingungen. Ein bereits freigegebener Beitrag bleibt öffentlich, bis eine neue Fassung freigegeben oder die Veröffentlichung zurückgezogen wird.
4. Wähle in der geschützten **Vorschau** das Testdatum vor und nach dem Öffnungstag. Vorher ist der Beitrag gesperrt. Ab dem Öffnungstag kannst du Karte und Datei ansehen. Die öffentliche Beispielansicht bleibt beim simulierten 5. Dezember.

Die Redaktion kann eigene Beiträge anlegen und einer bestätigten E-Mail-Adresse die Bearbeitung überlassen. Weitere Funktionen sind freie oder reservierte Tage, Teilnahme auf Anfrage, Tauschen von Öffnungstagen, eine Vorschau für Rückmeldemails, sichere Dateilinks, Rückzug, Löschung und Statistik nach Zustimmung. Im Beispielmodus kannst du die Mail-Anmeldungen für Advent und Newsletter unabhängig voneinander testen.

## Eigenen Kalender einrichten

Starte den Kalender ohne `--demo` in demselben Ordner. Eigene Daten und Beispieldaten liegen in getrennten Datenbanken.

1. **Kalenderdaten.** Wie heißt er, für welche Community ist er gedacht und in welchem Jahr öffnet er? Vorausgefüllt sind ein neutraler Name, ein kurzer Einführungstext, das aktuelle Jahr und `Europe/Berlin`. Die Türchen öffnen jeweils um Mitternacht vom 1. bis 24. Dezember. Das optionale Kalenderende legt fest, bis wann Beiträge, Bilder und Dateien erreichbar sind.
2. **Gestaltung.** Wähle eine Stilvorlage (Tanne, Fjord, Beere oder Papier) oder deine eigenen Farben: eine Hauptfarbe für Schrift, Linien, Buttons und das heutige Türchen, eine helle Zweitfarbe für ruhige Flächen und einen Hintergrund. Alle weiteren Töne leitet der Kalender daraus ab. Die Strichzeichnungen im Kopfbereich und in den Beispieltürchen übernehmen die Hauptfarbe. Optional lädst du dein Logo und ein eigenes Kopfbild hoch, das die Strichzeichnung ersetzt. Voreingestellt sind die Vorlage Tanne und eine klare Systemschrift.
3. **Teilnahme.** Wähle persönliche Zugänge mit freier Tageswahl, persönliche Zugänge mit vorheriger Zusage oder ein kurzes Formular ohne Konto. Lege eure Mitmachregeln fest und reserviere bei Bedarf einzelne Tage für die Redaktion. Ein persönlicher Echtzugang benötigt den eigenen Mailanbieter. Du kannst den Kalender mit dem Kurzformular auch ohne Mail betreiben.
4. **Prüfen und öffnen.** Prüfe Darstellung, Freigabe und Dateien in der Vorschau. Hinterlege die Datenschutzhinweise und bei Bedarf Impressum, Community-Link und Adresse für die Einbettung. Aktiviere die öffentliche Ansicht und Einreichungen, sobald dein Test abgeschlossen ist. Der eigene Kalender startet geschlossen.

[Hosting, Versand, Einbettung und Sicherung](BETRIEB.md) · [MIT-Lizenz](LICENSE)
