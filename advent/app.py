import hashlib
import hmac
import json
import os
import re
import secrets
import time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from . import pages
from .accounts import Accounts
from .contributions import Contributions
from .data import (DEFAULTS, EMPTY_DOOR, Problem, Store, config_from_form, content, has_door_content,
                   require_published_content, value)
from .mail import LABELS, Mailer
from .public_extras import Extras
from .web import Request, cookie, html, missing, redirect


STATIC = Path(__file__).resolve().parents[1] / "static"
STATIC_FILES = {"stil.css": "text/css", "kalender.js": "text/javascript"}
NOTES = {"saved": "Gespeichert.", "released": "Diese Fassung ist freigegeben. Die Kalenderzeit bestimmt, ab wann sie sichtbar ist.",
         "withdrawn": "Die Freigabe wurde zurückgezogen.", "assigned": "Der Beitrag wurde als Türchenentwurf gespeichert.",
         "declined": "Der Beitrag wurde abgelehnt.", "deleted": "Die Einreichung wurde gelöscht."}
SAMPLES = {1: "Eine brennende Kerze", 2: "Ein Papierstern", 3: "Ein Schneehaus zwischen Bäumen",
           4: "Ein Briefumschlag mit Herz", 5: "Eine Tasse Kakao"}


def foreground(background):
    channels = [int(background[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    luminance = sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    return "#000000" if luminance > 0.179 else "#ffffff"


class Calendar:
    defaults = DEFAULTS

    def __init__(self, store, mailer=None, *, demo=False, secure=True, clock=None, env=None):
        self.store = store
        self.mailer = mailer or Mailer()
        self.demo = demo
        self.secure = secure
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        if not self.store.filename.is_file():
            raise RuntimeError("Datenbank fehlt. Führe zuerst »python3 kalender.py --einrichten« aus.")
        with self.store.connect() as db:
            if bool(self.store.get(db, "demo")) != demo:
                raise RuntimeError("Beispielkalender und eigener Kalender brauchen getrennte Datenbanken.")
        self.env = os.environ if env is None else env
        self.accounts = Accounts(self, self.env)
        self.contributions = Contributions(self)
        self.extras = Extras(self)

    def today(self, config):
        if self.demo:
            return date(config["year"], 12, 5)
        return self.clock().astimezone(ZoneInfo(config["timezone"])).date()

    def __call__(self, environ, start_response):
        req = Request(environ, self.secure)
        head = req.method == "HEAD"
        config = DEFAULTS
        try:
            with self.store.connect() as db:
                config = self.store.get(db, "config")
                secret = self.store.get(db, "secret")
                if not config or not secret:
                    raise RuntimeError("Datenbank noch nicht eingerichtet.")
                config = dict(DEFAULTS, **config)
                req.secret = secret
                self.accounts.load(req, db)
                session = self.store.session_id(req.admin_session)
                req.admin = bool(req.admin_session and db.execute(
                    "SELECT 1 FROM sessions WHERE id = ? AND expires > ?", (session, int(time.time()))).fetchone())
            client = environ.get("REMOTE_ADDR", "")
            req.client = hmac.new(secret.encode(), client.encode(), hashlib.sha256).hexdigest()
            result = self.route(req, config)
        except FormError as error:
            result = self.page(req, config, "Bearbeiten", error.view, error.status)
        except Problem as error:
            result = self.page(req, config, "Hinweis", f'<p class="error" role="alert">{pages.h(error)}</p>'
                               '<p><a href="/">Zur Kalenderübersicht</a></p>', error.status)
        status, content_type, body, extra = result
        embedding = req.path == "/einbettung" and config.get("embed_origin") and config["public"] and status == "200 OK"
        ancestors = config["embed_origin"] if embedding else "'none'"
        headers = [("Content-Type", content_type), ("Content-Length", str(len(body))),
                   ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"),
                   ("Referrer-Policy", "no-referrer"),
                   ("X-Robots-Tag", "noindex" if (req.path != "/" or not config["public"] or self.demo) else "index"),
                   ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
                    "connect-src 'self'; form-action 'self'; base-uri 'none'; " + f"frame-ancestors {ancestors}")]
        if not embedding:
            headers.append(("X-Frame-Options", "DENY"))
        if req.set_csrf and content_type.startswith("text/html"):
            headers.append(("Set-Cookie", cookie(req.form_cookie, req.csrf, self.secure)))
        start_response(status, headers + extra)
        return [b"" if head else body]

    def page(self, req, config, title, body, status="200 OK", preview=False):
        tracked = (not req.admin and not req.member and not preview and config["public"] and config["statistics"] and
                   (req.path in {"/", "/mitmachen", "/mitmachen/konto", "/mitmachen/regeln", "/kalender-mails"} or req.path.startswith("/tuerchen/")))
        embedded = req.path == "/einbettung"
        return html(pages.page(config, title, body, req.csrf, req.admin and not embedded, self.demo, preview,
                               track=tracked, embed=embedded), status)

    def route(self, req, config):
        path = req.path
        if req.method == "HEAD":
            req.method = "GET"
        if req.method not in {"GET", "POST"}:
            raise Problem("Diese Methode wird nicht unterstützt.", "405 Method Not Allowed")
        if path == "/anmelden":
            return self.login(req, config)
        if path == "/anmelden/link":
            return self.accounts.entry(req, config, editor=True)
        if path == "/zugang":
            return self.accounts.confirm(req, config)
        if path == "/zugang/vorschau" and req.method == "POST":
            return self.accounts.preview(req)
        if path == "/kalender-mails":
            return self.extras.subscriptions(req, config)
        if path in {"/kalender-mails/bestaetigen", "/kalender-mails/abmelden"}:
            return self.extras.token(req, config, unsubscribe=path.endswith("abmelden"))
        if path == "/kalender-ereignis" and req.method == "POST":
            return self.extras.track(req, config)
        if path == "/einbettung" and req.method == "GET" and config["public"] and config["embed_origin"]:
            return self.public_page(req, config, False)
        if path == "/konto":
            return self.accounts.manage(req, config)
        if path == "/mitmachen/konto" and (config["public"] or req.member):
            return self.accounts.entry(req, config)
        if path == "/mitmachen/mein-tuerchen":
            return self.contributions.mine(req, config)
        if path == "/mitmachen/regeln" and config["public"]:
            return self.contributions.rules(req, config)
        if match := re.fullmatch(r"/beitrag/([0-9a-f]{32})(?:/(bild|datei|beschreibung|fassung))?", path):
            return self.contributions.handle(req, config, match[1], match[2] or "")
        if path in {"/pflege", "/vorschau", "/abmelden"} or path.startswith(("/pflege/", "/vorschau/")):
            if not req.admin:
                return redirect("/anmelden") if req.method == "GET" else self.forbidden()
        if path == "/pflege/beitraege":
            return self.contributions.admin(req, config)
        if path == "/pflege/statistik":
            return self.extras.statistics_admin(req, config)
        if path == "/pflege/verteiler" and req.method == "GET":
            return self.extras.mailing_admin(req, config)
        if req.admin and (match := re.fullmatch(r"/pflege/tuerchen/([1-9]|1\d|2[0-4])", path)):
            with self.store.connect() as db:
                managed = db.execute("SELECT id FROM contributions WHERE day = ?", (int(match[1]),)).fetchone()
            if managed:
                return redirect(f'/beitrag/{managed["id"]}')
        if req.method == "POST":
            if self.anonymous_submission(path, config):
                return self.submit(req, config)
            if req.admin:
                return self.admin_post(req, config)
            raise missing()
        if path.startswith("/static/"):
            asset = path.removeprefix("/static/")
            if asset in STATIC_FILES:
                return "200 OK", STATIC_FILES[asset], (STATIC / asset).read_bytes(), []
            raise missing()
        if path == "/gestaltung.css":
            return self.styles(config)
        if path == "/pflege" or path.startswith("/pflege/"):
            return self.admin_page(req, config)
        if self.anonymous_submission(path, config):
            view = pages.submit_page(config, req.csrf, secrets.token_hex(16), path=path)
            return self.page(req, config, "Beitrag einreichen", view)
        if path == "/mitmachen" and (req.member or config["public"] and config["participation"] != "form"):
            return self.contributions.entry(req, config)
        if path == "/mitmachen/danke" and self.submissions_open(config):
            return self.page(req, config, "Beitrag eingegangen", '<section class="heading"><h1>Danke für deinen Beitrag.</h1>'
                             '<p>Deine Einreichung wurde gespeichert und wird von der Redaktion geprüft.</p><a href="/">Zum Kalender</a></section>')
        preview = path == "/vorschau" or path.startswith("/vorschau/")
        if preview or config["public"]:
            return self.public_page(req, config, preview)
        if path == "/":
            return self.page(req, config, "Kalender", '<section class="heading"><h1>Der Adventskalender wird vorbereitet</h1>'
                             '<p>Schau später wieder vorbei.</p></section>')
        raise missing()

    @staticmethod
    def styles(config):
        fonts = {"serif": "Georgia, 'Times New Roman', serif", "sans": "system-ui, -apple-system, 'Segoe UI', sans-serif",
                 "mono": "ui-monospace, 'SF Mono', Menlo, monospace"}
        css = (f':root{{--page:{config["background"]};--page-text:{foreground(config["background"])};'
               f'--primary:{config["primary"]};--primary-text:{foreground(config["primary"])};'
               f'--accent:{config["accent"]};--accent-text:{foreground(config["accent"])};'
               f'--heading:{fonts[config["font"]]};}}')
        return "200 OK", "text/css; charset=utf-8", css.encode(), []

    @staticmethod
    def forbidden():
        raise Problem("Bitte melde dich zuerst im Pflegebereich an.", "403 Forbidden")

    @staticmethod
    def submissions_open(config):
        return config["public"] and config["submissions"]

    def anonymous_submission(self, path, config):
        return self.submissions_open(config) and (path == "/mitmachen" and config["participation"] == "form" or
                                                  path == "/mitmachen/schnell" and config["participation"] == "both")

    def login(self, req, config):
        if req.admin:
            return redirect("/pflege")
        if req.method == "POST":
            form, _ = req.form()
            self.store.limit("login", req.client, 8, 15 * 60)
            with self.store.connect() as db:
                correct = self.store.verify_password(db, form.get("password", ""))
            if not correct:
                raise Problem("Das Passwort stimmt nicht.", "403 Forbidden")
            with self.store.connect(write=True) as db:
                raw = self.store.create_session(db)
                db.execute("DELETE FROM limits WHERE bucket = 'login' AND client = ?", (req.client,))
            return redirect("/pflege", ("Set-Cookie", cookie(req.session_cookie, raw, self.secure, 8 * 3600)))
        field = pages.field("Pflegepasswort", "password", kind="password", maximum=256, required=True, extra='autocomplete="current-password"')
        body = '<section class="heading"><h1>Pflegebereich</h1><p>Melde dich mit dem Passwort deiner Kalenderinstanz an.</p></section>'
        personal = '<p><a href="/anmelden/link">Persönlichen Link für den Pflegezugang anfordern</a></p>' if self.accounts.editor_email or self.demo else ''
        return self.page(req, config, "Anmelden", body + pages.form("/anmelden", req.csrf, field, pages.button("Anmelden")) + personal)

    def submit(self, req, config):
        form, _ = req.form()
        if not re.fullmatch(r"[0-9a-f]{32}", form.get("request", "")):
            raise Problem("Bitte lade das Einreichungsformular neu.")
        try:
            if form.get("rights") != "1":
                raise Problem("Bitte bestätige, dass dein Beitrag veröffentlicht werden darf.")
            body = content(form)
            email = value(form, "email", 254)
            if email and not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", email):
                raise Problem("Bitte prüfe die E-Mail-Adresse oder lass das Feld leer.")
        except Problem as error:
            view = f'<p class="error" role="alert">{pages.h(error)}</p>' + pages.submit_page(config, req.csrf, form["request"], form, path=req.path)
            return self.page(req, config, "Beitrag einreichen", view, error.status)
        with self.store.connect() as db:
            previous = db.execute("SELECT 1 FROM inbox WHERE request = ?", (form["request"],)).fetchone()
        if previous:
            return redirect("/mitmachen/danke")
        self.store.limit("submit", req.client, 10, 3600)
        identifier = secrets.token_hex(12)
        initial = "pending" if self.mailer.mode == "smtp" else self.mailer.mode
        with self.store.connect(write=True) as db:
            if not self.anonymous_submission(req.path, dict(DEFAULTS, **self.store.get(db, "config"))):
                raise missing()
            cursor = db.execute("""
                INSERT INTO inbox(id, request, created, body, email, mail) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(request) DO NOTHING
            """, (identifier, form["request"], self.clock().isoformat(), json.dumps(body), email, initial))
            created = cursor.rowcount == 1
        if created and initial == "pending":
            status = self.mailer.send()
            with self.store.connect(write=True) as db:
                db.execute("UPDATE inbox SET mail = ? WHERE id = ?", (status, identifier))
        return redirect("/mitmachen/danke")

    def public_page(self, req, config, preview):
        path = (req.path.removeprefix("/vorschau") or "/") if preview else req.path
        if path == "/einbettung":
            path = "/"
        actual = self.today(config)
        simulated = req.option("datum") if preview else ""
        try:
            today = date.fromisoformat(simulated) if simulated else (date(config["year"], 12, 5) if preview else actual)
        except ValueError as error:
            raise Problem("Bitte wähle ein gültiges Testdatum.") from error
        draft_mode = preview and req.option("ansicht", "entwurf" if path != "/" else "freigabe") == "entwurf"
        options = "?" + urlencode({"datum": today.isoformat(), "ansicht": "entwurf" if draft_mode else "freigabe"}) if preview else ""
        if path == "/":
            with self.store.connect() as db:
                doors = []
                for number in range(1, 25):
                    draft, released, _ = self.store.door(db, number)
                    state, current = self.door_state(config, today, number, draft, released, draft_mode)
                    doors.append((number, state, current))
            return self.page(req, config, "Kalender", pages.calendar(config, doors, today, preview, draft_mode, options), preview=preview)
        if path == "/logo" and config["logo"]:
            return self.image(config["logo"])
        if path == "/kopfbild" and config.get("hero"):
            return self.image(config["hero"])
        match = re.fullmatch(r"/(tuerchen|bild|datei)/([1-9]|1\d|2[0-4])", path)
        if not match:
            raise missing()
        day = int(match[2])
        with self.store.connect() as db:
            draft, released, _ = self.store.door(db, day)
            neighbors = [other for other in range(1, 25) if other != day and
                         self.door_state(config, today, other, *self.store.door(db, other)[:2], draft_mode)[1]]
        _, current = self.door_state(config, today, day, draft, released, draft_mode)
        if match[1] == "tuerchen" and not preview and (req.admin or req.member):
            with self.store.connect() as db:
                managed = db.execute("SELECT id, owner FROM contributions WHERE day=?", (day,)).fetchone()
            if managed and (req.admin or req.member["id"] == managed["owner"]) and not current:
                return redirect(f'/beitrag/{managed["id"]}')
        if not current:
            raise missing()
        if match[1] == "datei":
            return self.media(current.get("download"), download=True)
        if match[1] == "bild":
            if current["image"]:
                return self.image(current["image"])
            if current["sample"]:
                return "200 OK", "image/webp", (STATIC / f'sample-{current["sample"]}.webp').read_bytes(), []
            raise missing()
        if current["sample"] and not current["alt"]:
            current = dict(current, alt=SAMPLES[current["sample"]])
        return self.page(req, config, f"Türchen {day}", pages.door_page(day, current, preview, options, neighbors), preview=preview)

    @staticmethod
    def door_state(config, today, day, draft, released, draft_mode):
        release = date(config["year"], 12, day)
        if draft_mode:
            has_draft = draft["title"] or has_door_content(draft)
            return ("draft", draft) if has_draft else ("empty", None)
        if config["archive_until"] and today > date.fromisoformat(config["archive_until"]):
            return "expired", None
        if today < release:
            return "future", None
        if released:
            return ("today" if today == release else "open"), released
        return "empty", None

    def image(self, key):
        return self.media(key)

    def media(self, key, *, download=False):
        if not key:
            raise missing()
        with self.store.connect() as db:
            image = db.execute("SELECT * FROM images WHERE id = ?", (key,)).fetchone()
        if image:
            extension = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}.get(image["mime"], "webp")
            headers = [("Content-Disposition", f'attachment; filename="beitrag.{extension}"')] if download else []
            return "200 OK", image["mime"], image["data"], headers
        raise missing()

    @staticmethod
    def free_days(db):
        available = []
        for day in range(1, 25):
            draft, published, _ = Store.door(db, day)
            if draft == EMPTY_DOOR and not published:
                available.append(day)
        return available

    def admin_page(self, req, config):
        path = req.path
        note = NOTES.get(req.option("info"), "")
        if path == "/pflege":
            if req.option("mail") in LABELS:
                note = LABELS[req.option("mail")]
            return self.page(req, config, "Einrichtung", pages.settings(config, req.csrf, self.mailer.mode, note))
        with self.store.connect() as db:
            if path == "/pflege/tuerchen":
                rows = [(day, *self.store.door(db, day)[:2]) for day in range(1, 25)]
                return self.page(req, config, "Türchen", pages.door_list(rows))
            if path == "/pflege/eingang":
                rows = db.execute("SELECT * FROM inbox ORDER BY created DESC, id DESC")
                return self.page(req, config, "Posteingang", pages.notice(note) + pages.inbox((row, json.loads(row["body"])) for row in rows))
            if match := re.fullmatch(r"/pflege/tuerchen/([1-9]|1\d|2[0-4])", path):
                day = int(match[1])
                return self.page(req, config, f"Türchen {day}", pages.door_edit(day, *self.store.door(db, day), req.csrf, note))
            if match := re.fullmatch(r"/pflege/eingang/([0-9a-f]{24})", path):
                row = db.execute("SELECT * FROM inbox WHERE id = ?", (match[1],)).fetchone()
                if row:
                    return self.page(req, config, "Einreichung", pages.inbox_edit(row, json.loads(row["body"]), self.free_days(db), req.csrf, note))
        raise missing()

    def admin_post(self, req, config):
        form, files = req.form()
        path = req.path
        if path == "/abmelden":
            with self.store.connect(write=True) as db:
                db.execute("DELETE FROM sessions WHERE id = ?", (self.store.session_id(req.admin_session),))
            return redirect("/", ("Set-Cookie", cookie(req.session_cookie, "", self.secure, 0)))
        if path == "/pflege/mailtest":
            self.store.limit("mailtest", req.client, 5, 3600)
            return redirect(f"/pflege?mail={self.mailer.send(test=True)}")
        if path == "/pflege":
            return self.save_settings(req, config, form, files)
        if match := re.fullmatch(r"/pflege/tuerchen/([1-9]|1\d|2[0-4])", path):
            return self.save_door(req, config, int(match[1]), form, files)
        if match := re.fullmatch(r"/pflege/eingang/([0-9a-f]{24})", path):
            return self.save_submission(req, config, match[1], form)
        raise missing()

    def save_settings(self, req, config, form, files):
        try:
            with self.store.connect(write=True) as db:
                current = self.store.get(db, "config")
                update = config_from_form(form, dict(DEFAULTS, **current), demo=self.demo)
                if update["year"] != current["year"] and not self.demo and db.execute(
                    "SELECT 1 FROM doors WHERE published IS NOT NULL LIMIT 1").fetchone():
                    raise Problem("Für ein neues Kalenderjahr eine eigene Instanz verwenden oder zuerst alle Freigaben zurückziehen.")
                previous = [current["logo"], current.get("hero")]
                update["logo"] = self.store.image(db, files.get("logo"), None if form.get("remove_logo") else previous[0])
                update["hero"] = self.store.image(db, files.get("hero"), None if form.get("remove_hero") else previous[1])
                self.store.set(db, "config", update)
                self.store.clean_images(db, previous, [update["logo"], update["hero"]])
        except Problem as error:
            view = f'<p class="error" role="alert">{pages.h(error)}</p>'
            entered = pages.settings_input(config, form)
            view += pages.settings(entered, req.csrf, self.mailer.mode)
            return self.page(req, config, "Einrichtung", view, error.status)
        return redirect("/pflege?info=saved")

    @staticmethod
    def check_revision(form, revision):
        if form.get("revision") != str(revision):
            raise Problem("Die Fassung wurde inzwischen geändert. Lade die Seite neu, bevor du weiterarbeitest.", "409 Conflict")

    def save_door(self, req, config, day, form, files):
        action = form.get("action") or "save"
        if action not in {"save", "publish", "withdraw"}:
            raise missing()
        with self.store.connect(write=True) as db:
            if db.execute("SELECT 1 FROM contributions WHERE day = ?", (day,)).fetchone():
                raise Problem("Dieses Türchen wird über seinen persönlichen Beitrag bearbeitet.", "409 Conflict")
            old, published, revision = self.store.door(db, day)
            self.check_revision(form, revision)
            draft = old
            try:
                if action != "withdraw":
                    draft = dict(old, **content(form, required=False), alt=value(form, "alt", 180))
                    image = self.store.image(db, files.get("image"), None if form.get("remove_image") else old["image"])
                    sample = None if image or form.get("remove_image") else old["sample"]
                    draft = dict(draft, image=image, sample=sample)
                    if action == "publish":
                        require_published_content(draft)
            except Problem as error:
                # Exit the transaction with an exception so incomplete image writes roll back.
                raise FormError(error, pages.door_edit(day, pages.door_input(old, form), published, revision, req.csrf, error=str(error))) from error
            public_copy = draft if action == "publish" else None if action == "withdraw" else published
            self.store.write_door(db, day, draft, public_copy, revision)
            self.store.clean_images(db, [old["image"], (published or EMPTY_DOOR)["image"]],
                                    [draft["image"], (public_copy or EMPTY_DOOR)["image"]])
        note = {"save": "saved", "publish": "released", "withdraw": "withdrawn"}[action]
        return redirect(f"/pflege/tuerchen/{day}?info={note}")

    def save_submission(self, req, config, identifier, form):
        action = form.get("action") or "save"
        if action not in {"save", "assign", "decline", "delete"}:
            raise missing()
        with self.store.connect(write=True) as db:
            row = db.execute("SELECT * FROM inbox WHERE id = ?", (identifier,)).fetchone()
            if not row:
                raise missing()
            self.check_revision(form, row["revision"])
            day = row["day"]
            if action == "delete" and row["status"] in {"assigned", "declined"}:
                db.execute("DELETE FROM inbox WHERE id = ?", (identifier,))
                return redirect("/pflege/eingang?info=deleted")
            if action == "delete" or (day and action in {"assign", "decline"}):
                raise Problem("Diese Aktion ist für den aktuellen Status nicht verfügbar.")
            try:
                body = content(form) if action != "decline" else json.loads(row["body"])
                if action == "assign":
                    selected = form.get("day", "")
                    if not selected.isdecimal() or len(selected) > 2 or int(selected) not in self.free_days(db):
                        raise Problem("Bitte wähle ein freies Türchen.")
                    day = int(selected)
                    _, _, revision = self.store.door(db, day)
                    self.store.write_door(db, day, dict(EMPTY_DOOR, **body), None, revision)
            except Problem as error:
                raise FormError(error, pages.inbox_edit(row, form, self.free_days(db), req.csrf, error=str(error))) from error
            status = "declined" if action == "decline" else "assigned" if day else "reviewed"
            db.execute("UPDATE inbox SET body = ?, status = ?, day = ?, revision = revision + 1 WHERE id = ?",
                       (json.dumps(body), status, day, identifier))
        note = {"save": "saved", "assign": "assigned", "decline": "declined"}[action]
        return redirect(f"/pflege/eingang/{identifier}?info={note}")


class FormError(Problem):
    def __init__(self, error, view):
        super().__init__(str(error), error.status)
        self.view = view
