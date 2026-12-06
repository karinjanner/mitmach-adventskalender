import hmac
import json
import re
import secrets
import time
from email.errors import HeaderParseError
from email.headerregistry import Address
from urllib.parse import urlsplit

from . import pages
from .data import Problem, Store, password_hash, value
from .web import cookie, redirect


SESSION_SECONDS = 7 * 86400
LINK_SECONDS = 1800
ADDRESS = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


def address(form, key="email"):
    email = value(form, key, 254).lower()
    try:
        if not ADDRESS.fullmatch(email) or email.startswith(".") or ".." in email:
            raise ValueError()
        Address(addr_spec=email)
    except (ValueError, HeaderParseError) as error:
        raise Problem("Bitte gib eine gültige E-Mail-Adresse ein.") from error
    return email


def public_origin(env):
    origin = env.get("ADVENT_ORIGIN", "").rstrip("/")
    url = urlsplit(origin)
    if origin and (url.scheme != "https" or not url.hostname or url.username or url.password or
                   url.path or url.query or url.fragment or not re.fullmatch(r"[A-Za-z0-9.:/\[\]-]+", origin)):
        raise ValueError("ADVENT_ORIGIN muss die öffentliche HTTPS-Kalenderadresse sein.")
    return origin


class Accounts:
    def __init__(self, app, env):
        self.app = app
        self.store = app.store
        self.origin = public_origin(env)
        self.editor_email = env.get("ADVENT_ADMIN_EMAIL", "").strip().lower()
        if self.editor_email and not ADDRESS.fullmatch(self.editor_email):
            raise ValueError("ADVENT_ADMIN_EMAIL muss eine gültige E-Mail-Adresse sein.")
        with self.store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS members (
                    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, name TEXT NOT NULL, credential TEXT
                );
                CREATE TABLE IF NOT EXISTS member_sessions (
                    id TEXT PRIMARY KEY, member TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS access_links (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL, name TEXT NOT NULL, purpose TEXT NOT NULL,
                    expires INTEGER NOT NULL
                );
            """)

    def load(self, req, db):
        raw = req.cookie(req.member_cookie)
        if raw:
            req.member = db.execute("""
                SELECT members.* FROM member_sessions JOIN members ON members.id = member_sessions.member
                WHERE member_sessions.id = ? AND member_sessions.expires > ?
            """, (Store.session_id(raw), int(time.time()))).fetchone()

    def enabled(self):
        return self.app.demo or (self.app.mailer.mode == "smtp" and bool(self.origin))

    def entry(self, req, config, editor=False):
        path = "/anmelden/link" if editor else "/mitmachen/konto"
        if req.method == "POST":
            form, _ = req.form()
            if not editor and form.get("action") == "password":
                return self.password_login(req, form)
            if not self.enabled():
                raise Problem("Der persönliche Mailzugang ist noch nicht eingerichtet.", "503 Service Unavailable")
            email = address(form)
            name = value(form, "name", 100, "Name")
            self.store.limit("link_client", req.client, 20, 3600)
            self.store.limit("link_total", "all", 100, 86400)
            key = hmac.new(req.secret.encode(), email.encode(), "sha256").hexdigest()
            self.store.limit("link_address", key, 3, 3600)
            self.store.limit("link_pause", key, 1, 60)
            permitted = (not editor or email == self.editor_email or (self.app.demo and email == "redaktion@example.org"))
            return self.offer(req, config, email, name, "editor" if editor else "member") if permitted else self.sent(req, config)
        fields = pages.field("Dein Name", "name", maximum=100, required=True)
        fields += pages.field("Deine E-Mail-Adresse", "email", kind="email", maximum=254, required=True)
        body = '<section class="heading"><h1>Persönlichen Einladungslink anfordern</h1><p>Mit dem Link öffnest du deinen eigenen Bereich.</p></section>'
        if self.enabled():
            body += pages.form(path, req.csrf, fields, pages.button("Einladungslink erhalten"))
        else:
            body += '<p class="notice">Der Mailzugang ist noch nicht eingerichtet.</p>'
        if not editor:
            fields = pages.field("E-Mail-Adresse deines Kontos", "email", kind="email", maximum=254, required=True)
            fields += pages.field("Dein Passwort", "password", kind="password", maximum=256, required=True)
            body += '<h2>Du hast schon ein Passwort?</h2>' + pages.form(path, req.csrf, fields, pages.button("Mit Passwort anmelden", "password"))
        return self.app.page(req, config, "Persönlicher Zugang", body)

    def offer(self, req, config, email, name, purpose):
        raw = secrets.token_urlsafe(32)
        now = int(time.time())
        with self.store.connect(write=True) as db:
            db.execute("DELETE FROM access_links WHERE expires <= ?", (now,))
            db.execute("INSERT INTO access_links VALUES (?, ?, ?, ?, ?)",
                       (Store.session_id(raw), email, name, purpose, now + LINK_SECONDS))
        path = f"/zugang#token={raw}"
        if self.app.demo:
            return self.sent(req, config, path)
        message = f"Guten Tag {name},\n\nöffne deinen persönlichen Zugang zum Adventskalender innerhalb von 30 Minuten:\n{self.origin}{path}"
        self.app.mailer.send(to=email, subject="Dein Kalenderzugang", text=message)
        return self.sent(req, config)

    def sent(self, req, config, demo_link=None):
        extra = (f'<p><a class="button" href="{pages.h(demo_link)}">Einladungslink im Probelauf öffnen</a></p>' if demo_link else '')
        return self.app.page(req, config, "Einladungslink", '<section class="heading"><h1>Prüfe deinen Posteingang</h1>'
                             '<p>Wenn für die angegebene Adresse ein Link ausgestellt wurde, kannst du ihn 30 Minuten lang nutzen.</p></section>' + extra)

    def preview(self, req):
        form, _ = req.form()
        token = value(form, "token", 43)
        with self.store.connect() as db:
            match = db.execute("SELECT name,email FROM access_links WHERE id=? AND expires>?",
                               (Store.session_id(token), int(time.time()))).fetchone()
        if not match:
            raise Problem("Der Link ist abgelaufen oder wurde bereits benutzt.", "410 Gone")
        return "200 OK", "application/json", json.dumps(dict(match)).encode(), []

    def confirm(self, req, config):
        if req.method == "GET":
            fields = pages.hidden("token", "")
            body = ('<section class="heading"><h1>Persönlichen Zugang bestätigen</h1>'
                    '<p id="access-account" role="status"></p><p>Bestätige deinen einmaligen Zugang. Bei Bedarf kannst du unter Mitmachen einen neuen Link anfordern.</p></section>')
            return self.app.page(req, config, "Zugang bestätigen", body + pages.form("/zugang", req.csrf, fields, pages.button("Zugang bestätigen")))
        form, _ = req.form()
        token = value(form, "token", 43)
        if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            raise Problem("Der Zugangslink ist unvollständig. Fordere unter Mitmachen einen neuen Link an.")
        digest = Store.session_id(token)
        with self.store.connect(write=True) as db:
            link = db.execute("SELECT * FROM access_links WHERE id = ? AND expires > ?", (digest, int(time.time()))).fetchone()
            if not link:
                raise Problem("Der Zugangslink ist abgelaufen oder wurde bereits benutzt. Fordere unter Mitmachen einen neuen Link an.", "410 Gone")
            db.execute("DELETE FROM access_links WHERE id = ?", (digest,))
            if link["purpose"] == "editor":
                if link["email"] != self.editor_email and not (self.app.demo and link["email"] == "redaktion@example.org"):
                    raise Problem("Der Pflegezugang steht für diese Adresse nicht zur Verfügung.")
                session = Store.create_session(db)
                return redirect("/pflege", ("Set-Cookie", cookie(req.session_cookie, session, self.app.secure, 8 * 3600)))
            db.execute("INSERT INTO members(id,email,name) VALUES (?, ?, ?) ON CONFLICT(email) DO NOTHING",
                       (secrets.token_hex(16), link["email"], link["name"]))
            member = db.execute("SELECT id FROM members WHERE email = ?", (link["email"],)).fetchone()
            return self.member_session(req, db, member["id"])

    def member_session(self, req, db, member_id):
        now = int(time.time())
        raw = secrets.token_urlsafe(32)
        db.execute("DELETE FROM member_sessions WHERE expires <= ?", (now,))
        db.execute("INSERT INTO member_sessions VALUES (?, ?, ?)", (Store.session_id(raw), member_id, now + SESSION_SECONDS))
        return redirect("/mitmachen/mein-tuerchen", ("Set-Cookie", cookie(req.member_cookie, raw, self.app.secure, SESSION_SECONDS)))

    def password_login(self, req, form):
        self.store.limit("member_password", req.client, 8, 900)
        email = address(form)
        password = value(form, "password", 256)
        with self.store.connect() as db:
            member = db.execute("SELECT * FROM members WHERE email = ?", (email,)).fetchone()
        salt, expected = (member["credential"] if member and member["credential"] else "00:" + "0" * 64).split(":")
        if not hmac.compare_digest(password_hash(password, bytes.fromhex(salt)).hex(), expected):
            raise Problem("E-Mail-Adresse oder Passwort stimmt nicht.", "403 Forbidden")
        with self.store.connect(write=True) as db:
            return self.member_session(req, db, member["id"])

    def manage(self, req, config):
        if not req.member:
            return redirect("/mitmachen/konto")
        if req.method == "POST":
            form, _ = req.form()
            with self.store.connect(write=True) as db:
                if form.get("action") == "logout":
                    db.execute("DELETE FROM member_sessions WHERE id = ?", (Store.session_id(req.cookie(req.member_cookie)),))
                    return redirect("/", ("Set-Cookie", cookie(req.member_cookie, "", self.app.secure, 0)))
                if form.get("action") != "set_password":
                    raise Problem("Diese Kontoaktion ist nicht verfügbar.")
                password = value(form, "password", 256)
                repeated = form.get("again")
                if len(password) < 14 or not hmac.compare_digest(password.encode(), (repeated or "").encode()):
                    raise Problem("Bitte gib zweimal dasselbe Passwort mit mindestens 14 Zeichen ein.")
                salt = secrets.token_bytes(16)
                db.execute("UPDATE members SET credential = ? WHERE id = ?",
                           (f"{salt.hex()}:{password_hash(password, salt).hex()}", req.member["id"]))
            return redirect("/mitmachen/mein-tuerchen?info=saved")
        fields = pages.field("Neues Passwort", "password", kind="password", maximum=256, required=True)
        fields += pages.field("Passwort wiederholen", "again", kind="password", maximum=256, required=True)
        body = ('<section class="heading"><h1>Dein Kalenderkonto</h1><p>Bei Bedarf kannst du zusätzlich ein Passwort festlegen.</p></section>'
                + pages.form("/konto", req.csrf, fields, pages.button("Passwort speichern", "set_password"))
                + pages.form("/konto", req.csrf, "", pages.button("Abmelden", "logout", True)))
        return self.app.page(req, config, "Dein Konto", body)
