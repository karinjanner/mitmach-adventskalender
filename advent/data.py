import hashlib
import hmac
import io
import json
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


DEFAULTS = {
    "title": "Mitmach-Adventskalender",
    "intro": "24 Türchen im Dezember. Dahinter warten Ideen und kleine Überraschungen aus unserer Community.",
    "timezone": "Europe/Berlin",
    "background": "#f6f4ef",
    "primary": "#2d5e52",
    "accent": "#dce8e1",
    "font": "sans",
    "privacy": "",
    "public": False,
    "submissions": False,
    "logo": None,
    "hero": None,
    "participation": "direct",
    "rules": "Teile etwas, das du selbst veröffentlicht hast oder veröffentlichen darfst. Falls dein Beitrag einen Link oder eine Datei enthält, erläutere gegebenenfalls den Zugang. Die Redaktion prüft Beiträge vor der Veröffentlichung.",
    "reserved": "",
    "archive_until": "",
    "imprint": "",
    "community": "",
    "embed_origin": "",
    "statistics": False,
    "mail_signups": False,
    "advent_form": "",
    "newsletter_form": "",
}
FONTS = {"sans": "Klar (Systemschrift)", "serif": "Klassisch (Georgia)", "mono": "Technisch (Monospace)"}
# Stilvorlagen: eine tragende Hauptfarbe, ein ruhiger Hintergrund und eine helle Zweitfarbe aus derselben Familie.
STYLES = {
    "tanne": ("Tanne · ruhiges Grün", {"background": "#f6f4ef", "primary": "#2d5e52", "accent": "#dce8e1"}),
    "fjord": ("Fjord · kühles Blau", {"background": "#f4f5f7", "primary": "#2f4d7a", "accent": "#dbe4f1"}),
    "beere": ("Beere · warmes Rot", {"background": "#f8f3f1", "primary": "#8f3444", "accent": "#f1dde0"}),
    "papier": ("Papier · Schwarz auf Hell", {"background": "#fbfaf7", "primary": "#1f1f1f", "accent": "#ece8df"}),
}
ZONES = ("Europe/Berlin", "Europe/Vienna", "Europe/Zurich", "UTC")
EMPTY_DOOR = dict(title="", text="", author="", link="", image=None, alt="", sample=None)
PBKDF2_ITERATIONS = 600_000


class Problem(Exception):
    def __init__(self, message, status="400 Bad Request"):
        super().__init__(message)
        self.status = status


def value(form, key, limit, required=False):
    result = form.get(key, "").strip()
    if required and not result:
        raise Problem(f"Bitte fülle das Feld „{required}“ aus.")
    if len(result) > limit:
        raise Problem(f"Ein Feld überschreitet die erlaubten {limit} Zeichen.")
    return result


def link(form, key):
    address = value(form, key, 1000)
    if not address:
        return ""
    try:
        target = urlsplit(address)
        if (target.scheme == "https" and target.hostname and not target.username
                and target.password is None and not re.search(r"[\s\\\x00-\x1f]", address)):
            return address
    except ValueError:
        pass
    raise Problem("Bitte gib eine vollständige HTTPS-Adresse ein.")


def content(form, required=True):
    draft = {
        "title": value(form, "title", 110, required and "Titel"),
        "text": value(form, "text", 5000),
        "author": value(form, "author", 100),
        "link": link(form, "link"),
    }
    if required and not has_door_content(draft):
        raise Problem("Bitte ergänze einen Text oder einen Link zum Beitrag.")
    return draft


def has_door_content(draft):
    return any(draft.get(key) for key in ("text", "image", "download", "link"))


def require_published_content(draft):
    if not draft.get("title") or not has_door_content(draft):
        raise Problem("Für die Freigabe braucht das Türchen einen Titel und einen Text, ein Bild oder einen Link.")
    if draft["image"] and not draft["alt"]:
        raise Problem("Bitte beschreibe das hochgeladene Türchenbild mit einem Alternativtext.")


def optional_date(form, key, year):
    raw = value(form, key, 10)
    if raw:
        try:
            end = date.fromisoformat(raw)
            if end < date(year, 12, 24):
                raise ValueError()
        except ValueError as error:
            raise Problem("Das Kalenderende muss am 24. Dezember oder später liegen.") from error
    return raw


def config_from_form(form, current, *, demo=False):
    try:
        year = int(form.get("year", ""))
        if year not in range(2020, 2101):
            raise ValueError()
    except ValueError as error:
        raise Problem("Bitte wähle ein Kalenderjahr zwischen 2020 und 2100.") from error
    timezone = value(form, "timezone", 65, "Zeitzone")
    try:
        ZoneInfo(timezone)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise Problem("Bitte wähle eine gültige Zeitzone, zum Beispiel Europe/Berlin.") from error
    font = form.get("font")
    if font not in FONTS:
        raise Problem("Bitte wähle eine Schrift aus der Liste.")
    style = form.get("style", "")
    if style and style not in STYLES:
        raise Problem("Bitte wähle eine Stilvorlage aus der Liste.")
    colors = dict(STYLES[style][1]) if style else {key: form.get(key, "") for key in ("background", "primary", "accent")}
    if any(not re.fullmatch(r"#[a-fA-F0-9]{6}", color) for color in colors.values()):
        raise Problem("Bitte wähle gültige Farben.")
    privacy = link(form, "privacy")
    submissions = form.get("submissions") == "1"
    if (submissions or form.get("statistics") == "1" or form.get("mail_signups") == "1") and not privacy and not demo:
        raise Problem("Hinterlege zuerst einen Link zu den Datenschutzhinweisen.")
    participation = form.get("participation", "form")
    if participation not in {"direct", "application", "form", "both"}:
        raise Problem("Bitte wähle einen Mitmach-Ablauf.")
    reserved = value(form, "reserved", 100)
    if reserved and not re.fullmatch(r"(?:[1-9]|1\d|2[0-4])(?: *, *(?:[1-9]|1\d|2[0-4]))*", reserved):
        raise Problem("Reservierte Tage als Zahlen von 1 bis 24 mit Kommas trennen.")
    embed = link(form, "embed_origin").rstrip("/")
    if embed and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", embed):
        raise Problem("Für die Einbettung wird nur die HTTPS-Adresse der Website benötigt, ohne Unterseite.")
    return dict(current, participation=participation, reserved=reserved,
                rules=value(form, "rules", 3000), archive_until=optional_date(form, "archive_until", year),
                embed_origin=embed, imprint=link(form, "imprint"), community=link(form, "community"),
                advent_form=link(form, "advent_form"), newsletter_form=link(form, "newsletter_form"),
                statistics=form.get("statistics") == "1", mail_signups=form.get("mail_signups") == "1", year=year, timezone=timezone, font=font, **colors,
                title=value(form, "title", 100, "Kalendername"), intro=value(form, "intro", 500),
                privacy=privacy, submissions=submissions, public=form.get("public") == "1")


def image_type(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    raise Problem("Bitte wähle ein Bild im Format PNG, JPG oder WebP.")


def normalize_artwork(raw):
    if len(raw) > 8 * 1024 * 1024:
        raise Problem("Türchenbilder dürfen höchstens 8 MB groß sein.")
    import warnings

    from PIL import Image, ImageOps

    image_type(raw)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as source:
                if source.width * source.height > 24_000_000:
                    raise ValueError()
                image = ImageOps.exif_transpose(source)
                image.thumbnail((2400, 2400))
                mode = "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
                clean = Image.new(mode, image.size)
                clean.paste(image.convert(mode))
                with io.BytesIO() as output:
                    clean.save(output, "WEBP", quality=86)
                    return output.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise Problem("Das Bild konnte nicht sicher gelesen werden. Bitte wähle ein anderes Bild.") from error


def password_hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)


class Store:
    def __init__(self, filename):
        self.filename = Path(filename)

    def configured(self):
        if not self.filename.is_file():
            return False
        with self.connect() as db:
            table = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'").fetchone()
            return bool(table and self.get(db, "credential"))

    @contextmanager
    def connect(self, write=False):
        db = sqlite3.connect(self.filename, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db
        finally:
            db.close()

    def setup(self, password, demo=False):
        if not 14 <= len(password) <= 256:
            raise Problem("Das Passwort muss zwischen 14 und 256 Zeichen lang sein.")
        self.filename.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS doors (
                    day INTEGER PRIMARY KEY CHECK(day BETWEEN 1 AND 24),
                    draft TEXT NOT NULL, published TEXT, revision INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS images (id TEXT PRIMARY KEY, mime TEXT NOT NULL, data BLOB NOT NULL);
                CREATE TABLE IF NOT EXISTS inbox (
                    id TEXT PRIMARY KEY, request TEXT UNIQUE NOT NULL, created TEXT NOT NULL,
                    body TEXT NOT NULL, email TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new',
                    day INTEGER, revision INTEGER NOT NULL DEFAULT 0, mail TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS limits (
                    bucket TEXT NOT NULL, client TEXT NOT NULL, period INTEGER NOT NULL,
                    count INTEGER NOT NULL, PRIMARY KEY(bucket, client)
                );
            """)
        salt = secrets.token_bytes(16)
        credential = f"{salt.hex()}:{password_hash(password, salt).hex()}"
        with self.connect(write=True) as db:
            existing = self.get(db, "config")
            if existing and bool(self.get(db, "demo")) != demo:
                raise Problem("Beispielkalender und eigener Kalender brauchen getrennte Datenbanken.")
            self.set(db, "demo", demo)
            self.set(db, "credential", credential)
            self.set(db, "secret", secrets.token_hex(32))
            db.execute("DELETE FROM sessions")
            if not existing:
                config = dict(DEFAULTS, year=date.today().year, instance=secrets.token_hex(8))
                if demo:
                    config.update(submissions=True, public=True, participation="both", statistics=True, mail_signups=True, reserved="24")
                self.set(db, "config", config)
                if demo:
                    self.add_examples(db)

    @staticmethod
    def get(db, key):
        row = db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    @staticmethod
    def set(db, key, value):
        db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value)))

    @staticmethod
    def add_examples(db):
        samples = (
            ("Ein Licht im Fenster", "Zünde ein Licht an und nimm dir eine Minute Zeit für einen ruhigen Start in den Dezember."),
            ("Ein Stern aus Papier", "Falte aus einem Stück Papier einen Stern. Auch alte Zeitschriftenseiten ergeben schöne Muster."),
            ("Drei Fragen für einen Winterspaziergang", "Was hörst du, wenn du stehen bleibst? Welche Farbe fällt dir zuerst auf? Was möchtest du vom Spaziergang mitnehmen?"),
            ("Ein Gruß zum Weitergeben", "Schreib jemandem eine kurze Nachricht und erzähl von einem Moment, an den du gern zurückdenkst."),
            ("Eine kleine Kakao-Pause", "Schieb eine Tasse Kakao oder Tee zwischen zwei Termine und trink sie in Ruhe."),
        )
        for day, (title, text) in enumerate(samples, 1):
            payload = json.dumps(dict(EMPTY_DOOR, title=title, text=text, sample=day))
            db.execute("INSERT INTO doors(day, draft, published) VALUES (?, ?, ?)", (day, payload, payload))

    @staticmethod
    def door(db, day):
        row = db.execute("SELECT * FROM doors WHERE day = ?", (day,)).fetchone()
        if row is None:
            return EMPTY_DOOR.copy(), None, 0
        return json.loads(row["draft"]), json.loads(row["published"] or "null"), row["revision"]

    @staticmethod
    def write_door(db, day, draft, published, revision):
        db.execute("""
            INSERT INTO doors VALUES (?, ?, ?, ?)
            ON CONFLICT(day) DO UPDATE SET draft = excluded.draft,
                published = excluded.published, revision = excluded.revision
        """, (day, json.dumps(draft), json.dumps(published) if published else None, revision + 1))

    @staticmethod
    def verify_password(db, password):
        credential = Store.get(db, "credential")
        if credential and len(password) <= 256:
            salt, expected = credential.split(":")
            return hmac.compare_digest(password_hash(password, bytes.fromhex(salt)).hex(), expected)
        return False

    @staticmethod
    def create_session(db):
        raw = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        db.execute("INSERT INTO sessions VALUES (?, ?)", (Store.session_id(raw), now + 8 * 3600))
        return raw

    @staticmethod
    def session_id(raw):
        return hashlib.sha256(raw.encode()).hexdigest()

    def limit(self, bucket, client, maximum, seconds):
        now = int(time.time())
        with self.connect(write=True) as db:
            db.execute("DELETE FROM limits WHERE period < ?", (now - 86400,))
            row = db.execute("SELECT period, count FROM limits WHERE bucket = ? AND client = ?",
                             (bucket, client)).fetchone()
            period, count = (row["period"], row["count"]) if row and row["period"] + seconds > now else (now, 0)
            if count >= maximum:
                raise Problem("Zu viele Versuche. Bitte warte etwas und probiere es erneut.", "429 Too Many Requests")
            db.execute("INSERT OR REPLACE INTO limits VALUES (?, ?, ?, ?)", (bucket, client, period, count + 1))

    @staticmethod
    def image(db, data, current, maximum=2):
        if not data:
            return current
        if len(data) > maximum * 1024 * 1024:
            raise Problem(f"Bilder dürfen höchstens {maximum} MB groß sein.")
        mime = image_type(data)
        key = secrets.token_hex(16)
        db.execute("INSERT INTO images VALUES (?, ?, ?)", (key, mime, data))
        return key

    @staticmethod
    def clean_images(db, candidates, retained):
        for key in set(candidates) - set(retained) - {None}:
            db.execute("DELETE FROM images WHERE id = ?", (key,))
