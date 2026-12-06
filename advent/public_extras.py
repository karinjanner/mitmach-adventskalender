import hmac
import re
import secrets
import time
from datetime import date

from . import pages as p
from .accounts import address
from .data import Problem, Store, value
from .web import missing, redirect


TOPICS = {"advent": "Advent-Mails", "newsletter": "Newsletter"}
EVENTS = {
    "door_open": "Türchen geöffnet", "door_view": "Beitrag angesehen", "freebie_download_click": "Dateidownload angeklickt",
    "freebie_link_click": "Beitragslink angeklickt", "door_too_early": "Künftiges Türchen angeklickt", "door_empty": "Leeres Türchen angeklickt",
    "door_expired": "Abgelaufenes Türchen angeklickt", "today_click": "Heutiges Türchen angeklickt", "door_browse": "Weitergeblättert",
    "door_close": "Karte geschlossen", "door_engaged": "Karte zehn Sekunden sichtbar", "door_author_click": "Anbieterlink angeklickt",
    "section_view": "Kalenderabschnitt angesehen", "community_click": "Zur Community", "participation_open": "Mitmachbereich geöffnet",
    "participation_rules": "Mitmachregeln geöffnet", "participation_start": "Beitrag begonnen", "mail_intent": "Mailbereich geöffnet",
    "mail_form_open": "Mailformular benutzt", "mail_external_click": "Externe Mailanmeldung angeklickt",
}


class Extras:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS mailing_lists (
                    email TEXT NOT NULL, topic TEXT NOT NULL, subscription TEXT NOT NULL UNIQUE,
                    confirmed TEXT NOT NULL, PRIMARY KEY(email, topic)
                );
                CREATE TABLE IF NOT EXISTS mailing_tokens (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL, topics TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS analytics (
                    day INTEGER NOT NULL, event TEXT NOT NULL, period TEXT NOT NULL, browser TEXT NOT NULL,
                    hits INTEGER NOT NULL, PRIMARY KEY(day, event, period, browser)
                );
            """)

    def subscriptions(self, req, config):
        if not config["public"] or not config["mail_signups"]:
            raise missing()
        local_topics = {key: label for key, label in TOPICS.items() if not config.get(f"{key}_form")}
        if req.method == "POST":
            form, _ = req.form()
            email = address(form)
            topics = [key for key in local_topics if form.get(key) == "1"]
            if not topics:
                raise Problem("Bitte wähle mindestens eine Mailart.")
            if not self.app.accounts.enabled():
                raise Problem("Die Mailanmeldung steht zurzeit noch nicht zur Verfügung.", "503 Service Unavailable")
            self.store.limit("mail_join", req.client, 10, 3600)
            lookup = hmac.new(req.secret.encode(), email.encode(), "sha256").hexdigest()
            self.store.limit("topic_email", lookup, 3, 3600)
            raw = secrets.token_urlsafe(32)
            now = int(time.time())
            with self.store.connect(write=True) as db:
                db.execute("DELETE FROM mailing_tokens WHERE expires <= ?", (now,))
                db.execute("INSERT INTO mailing_tokens VALUES (?, ?, ?, ?)",
                           (Store.session_id(raw), email, ",".join(topics), now + 86400))
            path = f"/kalender-mails/bestaetigen#token={raw}"
            if self.app.demo:
                action = f'<p><a class="button" href="{path}">Bestätigungslink im Probelauf öffnen</a></p>'
            else:
                origin = self.app.accounts.origin
                choices = " und ".join(TOPICS[key] for key in topics)
                self.app.mailer.send(to=email, subject="Deine Mailauswahl bestätigen",
                                     text=f"Ausgewählt: {choices}.\n\nBestätige die Auswahl innerhalb eines Tags:\n{origin}{path}")
                action = ""
            return self.app.page(req, config, "Mailauswahl bestätigen", '<h1>Bitte bestätige deine Auswahl</h1><p>Öffne dazu den Bestätigungslink.</p>' + action)
        fields = p.field("E-Mail-Adresse", "email", kind="email", maximum=254, required=True)
        fields += ''.join(p.check(label, key) for key, label in local_topics.items())
        heading = ('<section class="heading"><h1>Kalender-Mails und Newsletter</h1>'
                   '<p>Wähle die Mailart, die du erhalten willst. Beide Anmeldungen sind freiwillig.</p></section>')
        external = ''.join(f'<p><a class="button secondary" data-event="mail_external_click" rel="noreferrer" href="{p.h(config[f"{key}_form"])}">'
                           f'{p.h(label)} beim Versanddienst anmelden</a></p>' for key, label in TOPICS.items() if key not in local_topics)
        local = p.form(req.path, req.csrf, fields, p.button("Bestätigungslink erhalten")) if local_topics else ""
        return self.app.page(req, config, "Kalender-Mails", heading + local + external)

    def token(self, req, config, unsubscribe=False):
        title = "Mailart abmelden" if unsubscribe else "Mailauswahl bestätigen"
        heading = f'<h1>{title}</h1>'
        if req.method == "GET":
            return self.app.page(req, config, title, heading + p.form(req.path, req.csrf, p.hidden("token", ""), p.button(title)))
        form, _ = req.form()
        raw = value(form, "token", 43)
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
            raise Problem("Der Link ist unvollständig. Bitte öffne ihn aus deiner Mail.")
        with self.store.connect(write=True) as db:
            if unsubscribe:
                db.execute("DELETE FROM mailing_lists WHERE subscription = ?", (raw,))
                return self.app.page(req, config, title, '<h1>Abmeldung gespeichert</h1><p>Andere Mailarten bleiben aktiv.</p>')
            digest = Store.session_id(raw)
            token = db.execute("SELECT * FROM mailing_tokens WHERE id=? AND expires>?", (digest, int(time.time()))).fetchone()
            if not token:
                raise Problem("Dieser Bestätigungslink ist abgelaufen oder wurde schon verwendet.", "410 Gone")
            db.execute("DELETE FROM mailing_tokens WHERE id=?", (digest,))
            chosen = token["topics"].split(",")
            for topic in chosen:
                db.execute("INSERT INTO mailing_lists VALUES (?, ?, ?, ?) ON CONFLICT(email,topic) DO NOTHING",
                           (token["email"], topic, secrets.token_urlsafe(32), self.app.clock().isoformat()))
            rows = db.execute("SELECT * FROM mailing_lists WHERE email=?", (token["email"],)).fetchall()
        links = []
        for row in rows:
            path = f'/kalender-mails/abmelden#token={row["subscription"]}'
            links.append(f'<li>{p.h(TOPICS[row["topic"]])} · <a href="{path}">Abmelden</a></li>')
        return self.app.page(req, config, title, '<h1>Auswahl bestätigt</h1><p>Über diese Links kannst du einzelne Mailarten beenden.</p><ul>' + ''.join(links) + '</ul>')

    def mailing_admin(self, req, config):
        topic = req.option("liste")
        with self.store.connect() as db:
            rows = list(db.execute("SELECT * FROM mailing_lists ORDER BY topic, email"))
        if topic in TOPICS:
            origin = self.app.accounts.origin
            lines = ["E-Mail\tAbmeldelink"]
            for row in rows:
                if row["topic"] == topic:
                    email = row["email"]
                    if email[0] in "=+-@":
                        email = "'" + email
                    lines.append(f'{email}\t{origin}/kalender-mails/abmelden#token={row["subscription"]}')
            return "200 OK", "text/plain; charset=utf-8", "\n".join(lines).encode(), [("Content-Disposition", f'attachment; filename="{topic}.tsv"')]
        links = ''.join(f'<li>{p.h(label)} · {sum(row["topic"] == key for row in rows)} bestätigt · '
                        f'<a href="/pflege/verteiler?liste={key}">Liste mit Abmeldelinks exportieren</a></li>' for key, label in TOPICS.items())
        body = '<h1>Mail-Verteiler</h1><p>Für den eigenen Versanddienst stehen die bestätigten Adressen je Mailart bereit.</p><ul>' + links + '</ul>'
        return self.app.page(req, config, "Verteiler", body)

    def track(self, req, config):
        if not config["public"] or not config["statistics"] or req.admin:
            raise missing()
        form, _ = req.form()
        event = value(form, "event", 50)
        day = form.get("day", "0")
        browser = value(form, "browser", 64)
        if form.get("consent") != "1" or event not in EVENTS or not re.fullmatch(r"0|[1-9]|1\d|2[0-4]", day) or not re.fullmatch(r"[a-f0-9]{32}", browser):
            raise Problem("Statistikereignis ist ungültig.")
        self.store.limit("tracking", req.client, 1000, 3600)
        key = hmac.new(req.secret.encode(), browser.encode(), "sha256").hexdigest()
        period = self.app.today(config).isoformat()
        with self.store.connect(write=True) as db:
            db.execute("""
                INSERT INTO analytics VALUES (?, ?, ?, ?, 1)
                ON CONFLICT(day,event,period,browser) DO UPDATE SET hits=hits+1
            """, (int(day), event, period, key))
        return "200 OK", "text/plain; charset=utf-8", b"", []

    def statistics_admin(self, req, config):
        if req.method == "POST":
            form, _ = req.form()
            if form.get("reset") != "1":
                raise Problem("Bitte bestätige das Löschen der Statistik.")
            with self.store.connect(write=True) as db:
                db.execute("DELETE FROM analytics")
            return redirect("/pflege/statistik")
        with self.store.connect() as db:
            rows = list(db.execute("SELECT day,event,SUM(hits) AS hits,COUNT(DISTINCT browser) AS browsers FROM analytics GROUP BY day,event ORDER BY day,event"))
        values = ''.join(f'<li><span>{row["day"] or "Allgemein"} · {p.h(EVENTS[row["event"]])}</span>'
                         f'<small>{row["hits"]} Ereignisse · {row["browsers"]} Browser</small></li>' for row in rows)
        title = '<h1>Kalenderstatistik</h1><p>Nur Aufrufe mit Zustimmung. Browser sind keine eindeutigen Personen.</p>'
        body = title + ('<ul class="stat-list">' + values + '</ul>' if values else '<p>Es liegen noch keine Ereignisse vor.</p>')
        body += p.form(req.path, req.csrf, p.check("Alle Statistikdaten löschen", "reset"), p.button("Statistik zurücksetzen", secondary=True))
        return self.app.page(req, config, "Statistik", body)
