import json
import re
import secrets
from datetime import date, timedelta

from . import pages
from .accounts import address
from .data import EMPTY_DOOR, Problem, Store, content, has_door_content, image_type, link, normalize_artwork, value
from .web import missing, redirect


BIG_FORM = 34 * 1024 * 1024 + 128 * 1024
STATES = {"draft": "Entwurf", "application": "Teilnahme angefragt", "submitted": "Zur Prüfung eingereicht",
          "correction": "Korrektur erbeten", "rejected": "Abgelehnt", "approved": "Freigegeben", "withdrawn": "Zurückgezogen"}
ACTIONS = {"approve": "Freigeben", "correction": "Korrektur erbitten", "reject": "Ablehnen", "date": "Öffnungstag mitteilen"}
SIZES = {"application/pdf": "pdf", "image/png": "png", "image/jpeg": "jpg"}


def dump(item):
    return json.dumps(item, ensure_ascii=False)


def day_input(form, field="day"):
    raw = form.get(field, "")
    if not re.fullmatch(r"[1-9]|1\d|2[0-4]", raw):
        raise Problem("Bitte wähle ein Türchen von 1 bis 24.")
    return int(raw)


def review_checks(draft):
    checks = [("gift", "Beitrag geprüft")]
    if draft.get("download") or draft.get("link"):
        checks.append(("access", "Datei oder Link geprüft"))
    if draft.get("conditions") or draft.get("offer"):
        checks.append(("offer", "Bedingungen und ergänzende Hinweise geprüft"))
    return checks


class Contributions:
    def __init__(self, app):
        self.app = app
        self.store = app.store
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS contributions (
                    id TEXT PRIMARY KEY, day INTEGER UNIQUE, email TEXT NOT NULL, owner TEXT UNIQUE,
                    editorial INTEGER NOT NULL, link_access INTEGER NOT NULL, status TEXT NOT NULL,
                    draft TEXT NOT NULL, review TEXT, feedback TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL DEFAULT 0, mail TEXT NOT NULL DEFAULT 'off', permission_pending INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS contribution_history (
                    id TEXT PRIMARY KEY, contribution TEXT NOT NULL, kind TEXT NOT NULL, day INTEGER,
                    created TEXT NOT NULL, content TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS contribution_mail (
                    id TEXT PRIMARY KEY, contribution TEXT NOT NULL, email TEXT NOT NULL, subject TEXT NOT NULL,
                    body TEXT NOT NULL, notify_editor INTEGER NOT NULL, status TEXT NOT NULL, created TEXT NOT NULL
                );
            """)

    @staticmethod
    def get(db, identifier):
        item = db.execute("SELECT * FROM contributions WHERE id = ?", (identifier,)).fetchone()
        if not item:
            raise missing()
        return item

    @staticmethod
    def draft(item):
        return json.loads(item["draft"])

    @staticmethod
    def reviewed(item):
        return json.loads(item["review"]) if item["review"] else None

    @staticmethod
    def owns(req, item):
        return bool(req.admin or (req.member and req.member["id"] == item["owner"]))

    @staticmethod
    def check_revision(item, form):
        if form.get("revision") != str(item["revision"]):
            raise Problem("Der Beitrag wurde zwischenzeitlich geändert. Lade die Seite neu und prüfe den aktuellen Stand.", "409 Conflict")

    @staticmethod
    def reserved(config):
        return {int(day) for day in config["reserved"].split(",") if day.strip()}

    def available(self, db, config, member=False):
        days = self.app.free_days(db)
        assigned = {item[0] for item in db.execute("SELECT day FROM contributions WHERE day IS NOT NULL")}
        hidden = self.reserved(config) if member else set()
        today = self.app.today(config)
        return [day for day in days if day not in assigned and day not in hidden
                and (not member or today < date(config["year"], 12, day))]

    def claim(self, db, member):
        row = db.execute("SELECT * FROM contributions WHERE owner = ?", (member["id"],)).fetchone()
        if not row:
            row = db.execute("SELECT * FROM contributions WHERE email = ? AND editorial = 1 AND link_access = 1 AND owner IS NULL", (member["email"],)).fetchone()
            if row:
                db.execute("UPDATE contributions SET owner = ?, revision = revision + 1 WHERE id = ?", (member["id"], row["id"]))
                row = self.get(db, row["id"])
        return row

    def entry(self, req, config):
        if req.member:
            return redirect("/mitmachen/mein-tuerchen")
        body = ('<section class="heading"><h1>Beim Adventskalender mitmachen</h1>'
                '<p>Öffne deinen persönlichen Bereich, um einen Beitrag vorzubereiten und den Stand der Freigabe anzusehen.</p></section>'
                '<div class="actions"><a class="button" href="/mitmachen/konto">Einladungslink oder Anmeldung</a>'
                '<a class="button secondary" href="/mitmachen/regeln">Mitmachregeln lesen</a></div>')
        if config["participation"] == "both":
            body += '<p><a href="/mitmachen/schnell">Kurze Idee ohne Konto einreichen</a></p>'
        return self.app.page(req, config, "Mitmachen", body)

    def rules(self, req, config):
        return self.app.page(req, config, "Mitmachregeln", '<section class="heading"><h1>Mitmachregeln</h1></section>'
                             f'<p class="card content-text">{pages.h(config["rules"])}</p><p><a href="/mitmachen">Zum Mitmachen</a></p>')

    def mine(self, req, config):
        if not req.member:
            return redirect("/mitmachen/konto")
        with self.store.connect(write=True) as db:
            row = self.claim(db, req.member)
        if row:
            return redirect(f'/beitrag/{row["id"]}')
        if req.method == "POST":
            return self.reserve(req, config)
        if not self.app.submissions_open(config):
            return self.app.page(req, config, "Mitmachen", '<h1>Die Teilnahme ist gerade geschlossen.</h1>')
        with self.store.connect() as db:
            days = self.available(db, config, member=True)
        fields = '' if config["participation"] == "application" else self.day_select(days, "Freier Öffnungstag")
        fields += ('<p><a href="/mitmachen/regeln">Mitmachregeln lesen</a></p>'
                   + pages.check("Ich bin mit den Mitmachregeln einverstanden", "accept_rules"))
        heading = '<section class="heading"><h1>Dein Türchen vorbereiten</h1><p>Hallo ' + pages.h(req.member["name"]) + '.</p></section>'
        if not days:
            return self.app.page(req, config, "Mitmachen", heading + '<p>Es ist derzeit kein freier zukünftiger Tag verfügbar.</p>')
        label = "Teilnahme vorbereiten" if config["participation"] == "application" else "Mein Türchen gestalten"
        return self.app.page(req, config, "Mitmachen", heading + pages.form(req.path, req.csrf, fields, pages.button(label))
                             + '<p><a href="/konto">Mein Konto</a></p>')

    def reserve(self, req, config):
        form, _ = req.form()
        if form.get("accept_rules") != "1":
            raise Problem("Bitte bestätige die Mitmachregeln.")
        with self.store.connect(write=True) as db:
            current = dict(self.app.defaults, **self.store.get(db, "config"))
            if not self.app.submissions_open(current) or current["participation"] == "form":
                raise Problem("Die Teilnahme ist gerade geschlossen.")
            row = self.claim(db, req.member)
            if row:
                return redirect(f'/beitrag/{row["id"]}')
            available = self.available(db, current, member=True)
            application = current["participation"] == "application"
            day = None if application else day_input(form)
            if not available or (day and day not in available):
                raise Problem("Der gewählte Tag ist inzwischen vergeben. Bitte wähle einen freien Tag.", "409 Conflict")
            identifier = self.create(db, day, req.member["email"], name=req.member["name"], owner=req.member["id"])
        return redirect(f"/beitrag/{identifier}")

    @staticmethod
    def day_select(days, label, name="day"):
        options = ''.join(f'<option value="{day}">{day}. Dezember</option>' for day in days)
        return f'<label>{pages.h(label)}<select name="{name}"><option value="">Bitte wählen</option>{options}</select></label>'

    def create(self, db, day, email, *, name="", owner=None, editorial=False, link_access=False):
        if email and db.execute("SELECT 1 FROM contributions WHERE email = ?", (email,)).fetchone():
            raise Problem("Für diese E-Mail-Adresse ist bereits ein Beitrag vorhanden.", "409 Conflict")
        identifier = secrets.token_hex(16)
        draft = dict(EMPTY_DOOR, author=name, link_label="", contact=email)
        db.execute("INSERT INTO contributions(id,day,email,owner,editorial,link_access,status,draft) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (identifier, day, email, owner, editorial, link_access, "draft", dump(draft)))
        if day:
            self.sync_door(db, day, draft)
        return identifier

    def sync_door(self, db, day, draft, publish=False, withdraw=False):
        if day:
            _, published, rev = self.store.door(db, day)
            public_version = self.public_fields(draft) if publish else None if withdraw else published
            self.store.write_door(db, day, draft, public_version, rev)

    @staticmethod
    def public_fields(draft):
        return {key: draft.get(key) for key in (*EMPTY_DOOR, "website", "download", "link_label")}

    def member_editable(self, req, config, row):
        return req.admin or row["editorial"] or not row["day"] or self.app.today(config) < date(config["year"], 12, row["day"])

    def receive_files(self, db, files, form, existing):
        upload = files.get("download")
        result = dict(existing)
        if upload:
            if len(upload) > 25 * 1024 * 1024:
                raise Problem("Anhänge dürfen höchstens 25 MB groß sein.")
            mime = "application/pdf" if upload.startswith(b"%PDF-") and b"%%EOF" in upload[-2048:] else image_type(upload)
            if mime not in SIZES:
                raise Problem("Bitte wähle eine PDF-, JPG- oder PNG-Datei.")
            key = secrets.token_hex(16)
            db.execute("INSERT INTO images VALUES (?, ?, ?)", (key, mime, upload))
            result.update(download=key, link="")
        elif form.get("remove_download") or result["link"]:
            result["download"] = None
        old_image = None if form.get("remove_image") else existing.get("image")
        artwork = files.get("image")
        result["image"] = self.store.image(db, normalize_artwork(artwork) if artwork else None, old_image, maximum=8)
        if result["image"] or form.get("remove_image"):
            result["sample"] = None
        return result

    def collect_draft(self, db, config, row, form, files):
        existing = self.draft(row)
        public = content(form, required=False)
        fields = {key: value(form, key, limit) for key, limit in {"alt":180, "offer":1000, "target":300, "benefit":400, "facts":1000, "format":80, "conditions":500, "link_label":80}.items()}
        fields.update(website=link(form, "website"), rights=form.get("rights") == "1",
                      image_help=form.get("image_help") == "1", text_help=form.get("text_help") == "1")
        fields["contact"] = address(form, "contact") if form.get("contact") else row["email"]
        accepted = form.get("accept_rules") == "1"
        fields["rules"] = self.rule_version(config) if accepted else existing.get("rules")
        return self.receive_files(db, files, form, dict(existing, **public, **fields))

    @staticmethod
    def rule_version(config):
        return Store.session_id(config["rules"])

    def validate(self, config, draft, *, release=False, waive_rights=False):
        if not draft.get("title"):
            raise Problem("Bitte gib deinem Beitrag einen Titel.")
        if not draft.get("rights") and not waive_rights:
            raise Problem("Bitte bestätige die Nutzungsrechte.")
        if not release and draft.get("rules") != self.rule_version(config):
            raise Problem("Bitte bestätige die aktuellen Mitmachregeln.")
        has_brief = draft.get("text_help") and draft.get("facts")
        if not (has_door_content(draft) or (not release and has_brief)):
            raise Problem("Ergänze einen Text, ein Bild, eine Datei oder einen Link. Für Beschreibungshilfe kannst du der Redaktion stattdessen Stichpunkte mitgeben.")
        if release and draft.get("image") and not draft.get("alt"):
            raise Problem("Für die Veröffentlichung braucht das Bild einen Alternativtext.")

    def clean(self, db, *versions):
        keys = {item.get(field) for item in versions if item for field in ("image", "download")} - {None}
        if not keys:
            return
        kept = []
        for row in db.execute("SELECT draft, review FROM contributions UNION ALL SELECT draft, published FROM doors UNION ALL SELECT content, NULL FROM contribution_history"):
            kept.extend(json.loads(item) for item in row if item)
        retained = {item.get(field) for item in kept for field in ("image", "download")}
        self.store.clean_images(db, keys, retained)

    def note(self, row, action, day=None, draft=None, text=""):
        names = {"approve": "Dein Beitrag ist freigegeben", "correction": "Bitte überarbeite deinen Beitrag", "reject": "Rückmeldung zu deinem Beitrag",
                 "date": "Dein Öffnungstag hat sich geändert", "received": "Dein Beitrag ist angekommen", "assignment": "Deine Teilnahme ist bestätigt"}
        contact = (draft or {}).get("contact") or row["email"]
        subject = names[action]
        message = subject + "."
        if day:
            message += f"\n\nÖffnungstag: {day}. Dezember."
        if text:
            message += f"\n\n{str(text).strip()}"
        if self.app.accounts.origin:
            message += f"\n\nDein Kalenderbereich: {self.app.accounts.origin}/mitmachen"
        return contact, subject, message

    def queue_mail(self, db, identifier, message, *, notify_editor=False):
        target, subject, body = message
        job = secrets.token_hex(12)
        db.execute("UPDATE contribution_mail SET status='superseded' WHERE contribution=? AND status='pending'", (identifier,))
        db.execute("INSERT INTO contribution_mail VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (job, identifier, target, subject, body, notify_editor, "pending", self.app.clock().isoformat()))
        return job

    def send(self, job):
        with self.store.connect(write=True) as db:
            record = db.execute("SELECT * FROM contribution_mail WHERE id=? AND status='pending'", (job,)).fetchone()
            if not record:
                return
            db.execute("UPDATE contribution_mail SET status='sending' WHERE id=?", (job,))
        status = self.app.mailer.mode if self.app.mailer.mode != "smtp" else "off"
        if self.app.mailer.mode == "smtp":
            if record["email"]:
                status = self.app.mailer.send(to=record["email"], subject=record["subject"], text=record["body"])
            if record["notify_editor"]:
                self.app.mailer.send()
        with self.store.connect(write=True) as db:
            db.execute("UPDATE contribution_mail SET status=? WHERE id=?", (status, job))
            latest = db.execute("SELECT id FROM contribution_mail WHERE contribution=? ORDER BY rowid DESC LIMIT 1", (record["contribution"],)).fetchone()
            if latest and latest["id"] == job:
                db.execute("UPDATE contributions SET mail=? WHERE id=?", (status, record["contribution"]))

    def render(self, req, config, row):
        from . import contribution_pages as view
        editable = self.member_editable(req, config, row)
        with self.store.connect() as db:
            days = self.available(db, config)
            mail_jobs = list(db.execute("SELECT id,status,subject,created FROM contribution_mail WHERE contribution=? ORDER BY rowid DESC LIMIT 8", (row["id"],)))
            history = list(db.execute("SELECT id, kind, day, created FROM contribution_history WHERE contribution=? ORDER BY created DESC", (row["id"],)))
            occupied = list(db.execute("SELECT id, day, revision, draft FROM contributions WHERE day IS NOT NULL AND id != ? ORDER BY day", (row["id"],)))
        body = view.editor(self, req, config, row, editable, days, occupied, history, mail_jobs)
        return self.app.page(req, config, "Türchen bearbeiten", body, preview=True)

    def handle(self, req, config, identifier, operation=""):
        if not req.admin and not req.member:
            return redirect("/mitmachen/konto")
        with self.store.connect() as db:
            row = self.get(db, identifier)
            if not self.owns(req, row):
                raise missing()
        if operation == "beschreibung" and req.admin:
            from .descriptions import description_view
            if req.method == "POST":
                form, _ = req.form()
                self.check_revision(row, form)
            return description_view(self, req, config, row, generate=req.method == "POST")
        if operation == "fassung" and req.method == "GET":
            from . import contribution_pages as view
            history = self.history_item(identifier, req.option("id"))
            body = view.card(identifier, history["day"], json.loads(history["content"]), reviewer=True, history=history["id"])
            return self.app.page(req, config, "Gespeicherte Fassung", body + f'<p><a href="/beitrag/{identifier}">Zum Beitrag</a></p>', preview=True)
        if operation in {"bild", "datei"} and req.method == "GET":
            history_id = req.option("fassung")
            if history_id:
                draft = json.loads(self.history_item(identifier, history_id)["content"])
            else:
                draft = self.reviewed(row) if req.option("stand") == "pruefung" else self.draft(row)
            return self.app.media((draft or {}).get("image" if operation == "bild" else "download"), download=operation == "datei" and req.option("download") == "1")
        if req.method == "GET" and not operation:
            return self.render(req, config, row)
        if req.method != "POST" or operation:
            raise missing()
        form, files = req.form(BIG_FORM)
        action = form.get("action", "save")
        if action in {"review_preview", "review_confirm", "move", "grant", "delete", "unpublish", "suggest"}:
            if not req.admin:
                raise missing()
            return self.editor_action(req, config, identifier, action, form)
        return self.member_action(req, config, identifier, action, form, files)

    def member_action(self, req, config, identifier, action, form, files):
        if action not in {"save", "submit", "recall", "adopt"}:
            raise missing()
        job = None
        with self.store.connect(write=True) as db:
            row = self.get(db, identifier)
            if not self.owns(req, row) or not self.member_editable(req, config, row):
                raise Problem("Dieses Türchen kann nur noch von der Redaktion bearbeitet werden.", "403 Forbidden")
            self.check_revision(row, form)
            old = self.draft(row)
            if action == "adopt":
                day = day_input(form)
                if row["day"] or config["participation"] not in {"direct", "both"} or day not in self.available(db, config, member=True):
                    raise Problem("Bitte wähle einen freien künftigen Öffnungstag.")
                db.execute("UPDATE contributions SET day=?, review=NULL, status='draft', revision=revision+1 WHERE id=?", (day, identifier))
                self.sync_door(db, day, old)
            elif action == "recall":
                if not row["review"]:
                    raise Problem("Es liegt gerade keine Prüffassung vor.")
                db.execute("UPDATE contributions SET review=NULL, status='withdrawn', revision=revision+1 WHERE id=?", (identifier,))
                self.clean(db, self.reviewed(row))
            else:
                draft = self.collect_draft(db, config, row, form, files)
                if action == "submit":
                    self.validate(config, draft)
                    frozen = dump(draft)
                    self.add_history(db, identifier, "Prüffassung", row["day"], draft)
                    status = "submitted" if row["day"] else "application"
                    job = self.queue_mail(db, identifier, self.note(row, "received", row["day"], draft), notify_editor=not req.admin)
                    db.execute("UPDATE contributions SET review=?, status=?, mail='pending' WHERE id=?", (frozen, status, identifier))
                db.execute("UPDATE contributions SET draft=?, revision=revision+1 WHERE id=?", (dump(draft), identifier))
                self.sync_door(db, row["day"], draft)
                if req.admin and action == "save" and form.get("day"):
                    self.move(db, config, row, form)
                self.clean(db, old, self.reviewed(row))
        if job:
            self.send(job)
        return redirect(f"/beitrag/{identifier}?info={'submitted' if action == 'submit' else 'saved'}")

    def history_item(self, identifier, history_id):
        with self.store.connect() as db:
            row = db.execute("SELECT * FROM contribution_history WHERE id=? AND contribution=?", (history_id, identifier)).fetchone()
        if not row:
            raise missing()
        return row

    def add_history(self, db, identifier, kind, day, draft):
        db.execute("INSERT INTO contribution_history VALUES (?, ?, ?, ?, ?, ?)",
                   (secrets.token_hex(12), identifier, kind, day, self.app.clock().isoformat(), dump(draft)))

    def admin(self, req, config):
        if req.method == "POST":
            form, _ = req.form()
            day = day_input(form)
            email = address(form)
            with self.store.connect(write=True) as db:
                if day not in self.available(db, config):
                    raise Problem("Der Tag ist inzwischen vergeben.", "409 Conflict")
                identifier = self.create(db, day, email, name=value(form, "name", 100), editorial=True, link_access=form.get("grant") == "1")
            return redirect(f"/beitrag/{identifier}")
        with self.store.connect() as db:
            rows = list(db.execute("SELECT * FROM contributions ORDER BY day IS NULL, day, id"))
            days = self.available(db, config)
        from . import contribution_pages as view
        return self.app.page(req, config, "Teilnehmende Beiträge", view.overview(self, req, rows, days, config))

    def editor_action(self, req, config, identifier, action, form):
        job = None
        with self.store.connect(write=True) as db:
            row = self.get(db, identifier)
            self.check_revision(row, form)
            if action in {"review_preview", "review_confirm"}:
                result = self.review(req, db, config, row, action, form)
                if action == "review_preview":
                    return result
                if result:
                    job = self.queue_mail(db, identifier, result)
            elif action == "move":
                self.move(db, config, row, form)
            elif action == "grant":
                if not row["editorial"]:
                    raise Problem("Der redaktionelle Zugang steht für dieses Türchen nicht zur Verfügung.")
                db.execute("UPDATE contributions SET link_access=1, revision=revision+1 WHERE id=?", (identifier,))
            elif action == "unpublish":
                if not row["day"]:
                    raise missing()
                _, old_public, _ = self.store.door(db, row["day"])
                self.sync_door(db, row["day"], self.draft(row), withdraw=True)
                db.execute("UPDATE contributions SET status='withdrawn', review=NULL, revision=revision+1 WHERE id=?", (identifier,))
                self.clean(db, old_public, self.reviewed(row))
            elif action == "delete":
                if form.get("confirm_delete") != "1":
                    raise Problem("Bitte bestätige das dauerhafte Löschen ausdrücklich.")
                recent = db.execute("SELECT 1 FROM contribution_mail WHERE contribution=? AND status='sending' AND created>?",
                                    (identifier, (self.app.clock().replace(microsecond=0) - timedelta(minutes=3)).isoformat())).fetchone()
                if recent:
                    raise Problem("Für den Beitrag läuft gerade eine Mailübergabe. Bitte versuche es in einigen Minuten erneut.", "409 Conflict")
                old_public = None
                if row["day"]:
                    _, old_public, _ = self.store.door(db, row["day"])
                    db.execute("DELETE FROM doors WHERE day=?", (row["day"],))
                history = [json.loads(item[0]) for item in db.execute("SELECT content FROM contribution_history WHERE contribution=?", (identifier,))]
                db.execute("DELETE FROM contribution_history WHERE contribution=?", (identifier,))
                db.execute("DELETE FROM contribution_mail WHERE contribution=?", (identifier,))
                db.execute("DELETE FROM contributions WHERE id=?", (identifier,))
                self.clean(db, old_public, self.draft(row), self.reviewed(row), *history)
                return redirect("/pflege/beitraege?info=deleted")
            elif action == "suggest":
                return redirect(f"/beitrag/{identifier}/beschreibung")
        if job:
            self.send(job)
        return redirect(f"/beitrag/{identifier}?info=saved")

    def review(self, req, db, config, row, action, form):
        from . import contribution_pages as view
        decision = form.get("decision")
        if decision not in ACTIONS:
            raise Problem("Bitte wähle eine Prüfentscheidung.")
        feedback = value(form, "feedback", 2000)
        if decision in {"correction", "reject"} and not feedback:
            raise Problem("Bitte ergänze einen Hinweis zur Entscheidung.")
        frozen = self.reviewed(row)
        draft = self.draft(row)
        checked = frozen or draft
        checks = review_checks(checked)
        day = row["day"]
        old_public = self.store.door(db, day)[1] if day else None
        waive = form.get("waive") == "1" and bool(row["editorial"] and not old_public and not frozen)
        if decision == "approve":
            if any(form.get(key) != "1" for key, _ in checks):
                raise Problem("Bitte bestätige die angezeigten Prüfpunkte.")
            if not day:
                day = day_input(form)
                if day not in self.available(db, config, member=True):
                    raise Problem("Bitte wähle einen freien zukünftigen Tag.")
                if not frozen:
                    raise Problem("Die Teilnahme wurde noch nicht eingereicht.")
            else:
                self.validate(config, checked, release=True, waive_rights=waive)
        if decision == "date" and not old_public:
            raise Problem("Für eine Datumsmitteilung muss das Türchen zuerst freigegeben sein.")
        message = self.note(row, "assignment" if decision == "approve" and not row["day"] else decision, day, checked, feedback)
        if action == "review_preview":
            return self.app.page(req, config, "Rückmeldung prüfen", view.mail_preview(req, row, form, message, waive, checks), preview=True)
        if decision == "date":
            db.execute("UPDATE contributions SET mail='pending', revision=revision+1 WHERE id=?", (row["id"],))
            return message
        status = {"approve": "approved", "correction": "correction", "reject": "rejected"}[decision]
        if decision == "approve":
            if row["day"]:
                _, _, revision = self.store.door(db, day)
                self.store.write_door(db, day, draft, self.public_fields(checked), revision)
                self.add_history(db, row["id"], "Freigabe", day, checked)
            else:
                self.sync_door(db, day, draft)
                status = "draft"
        db.execute("UPDATE contributions SET day=?, review=NULL, status=?, feedback=?, permission_pending=?, mail=?, revision=revision+1 WHERE id=?",
                   (day, status, feedback, int(waive if decision == "approve" else row["permission_pending"]), "off" if waive else "pending", row["id"]))
        self.clean(db, old_public, frozen)
        return None if waive else message

    def move(self, db, config, row, form):
        day = day_input(form)
        source = row["day"]
        if not source or day == source:
            raise Problem("Bitte wähle einen anderen Öffnungstag.")
        target = db.execute("SELECT * FROM contributions WHERE day=?", (day,)).fetchone()
        if target:
            expected = f'{target["id"]}:{target["revision"]}'
            if form.get("swap") != expected or form.get("confirm_swap") != "1":
                raise Problem("Bitte wähle die aktuelle Tauschfassung und bestätige den Tausch.", "409 Conflict")
        elif day not in self.available(db, config):
            raise Problem("Dieser Öffnungstag ist belegt.", "409 Conflict")
        from_draft, from_published, from_rev = self.store.door(db, source)
        to_draft, to_published, to_rev = self.store.door(db, day)
        db.execute("UPDATE contribution_mail SET status='superseded' WHERE contribution=? AND status='pending'", (row["id"],))
        db.execute("UPDATE contributions SET day=NULL WHERE id=?", (row["id"],))
        if target:
            db.execute("UPDATE contribution_mail SET status='superseded' WHERE contribution=? AND status='pending'", (target["id"],))
            db.execute("UPDATE contributions SET day=?, revision=revision+1 WHERE id=?", (source, target["id"]))
        db.execute("UPDATE contributions SET day=?, revision=revision+1 WHERE id=?", (day, row["id"]))
        self.store.write_door(db, day, from_draft, from_published, to_rev)
        self.store.write_door(db, source, to_draft, to_published, from_rev)
