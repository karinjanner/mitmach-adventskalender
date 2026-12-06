import io
import re
import tempfile
import unittest
from datetime import datetime
from http.cookies import SimpleCookie
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlencode, urlsplit
from wsgiref.util import setup_testing_defaults
from wsgiref.validate import validator

from advent.app import Calendar
from advent.data import Store
from advent.mail import Mailer
from kalender import create_app

PASSWORD = "Ein-erfundenes-Pflegepasswort"
SETTINGS = dict(title="Winter in der Nachbarschaft", intro="Wir teilen Ideen.", year="2027", timezone="Europe/Berlin",
                font="sans", primary="#352740", accent="#eac1a3", background="#f2eee9",
                privacy="https://example.org/datenschutz", public="1", submissions="1")
DRAFT = dict(title="Ein gefalteter Gruß", text="Eine Idee zum Ausprobieren.", author="Winterkreis",
             link="https://example.org/idee")


class Client:
    def __init__(self, app):
        self.app = validator(app)
        self.cookies = SimpleCookie()
        self.csrf = ""

    def request(self, url, method="GET", form=None, files=None, csrf=True):
        target = urlsplit(url)
        env = {}
        setup_testing_defaults(env)
        env.update(PATH_INFO=target.path, QUERY_STRING=target.query, REQUEST_METHOD=method,
                   HTTP_COOKIE="; ".join(f"{key}={item.value}" for key, item in self.cookies.items()),
                   REMOTE_ADDR="192.0.2.15", **{"wsgi.errors": io.StringIO()})
        if method == "POST":
            form = dict(form or {})
            if csrf:
                form["csrf"] = self.csrf
            media, data = self.encode(form, files)
            env.update(CONTENT_TYPE=media, CONTENT_LENGTH=str(len(data)), **{"wsgi.input": io.BytesIO(data)})
        status, headers = [], []

        def start_response(code, values, exc_info=None):
            status.append(int(code.split()[0]))
            headers.extend(values)

        response = self.app(env, start_response)
        try:
            body = b"".join(response)
        finally:
            response.close()
        for name, value in headers:
            if name == "Set-Cookie":
                self.cookies.load(value)
        csrf_name = next((name for name in self.cookies if name.endswith("advent_form")), None)
        self.csrf = self.cookies[csrf_name].value if csrf_name else ""
        return status[0], dict(headers), body

    @staticmethod
    def encode(form, files):
        if not files:
            return "application/x-www-form-urlencoded", urlencode(form).encode()
        boundary = b"synthetic-form-boundary"
        parts = []
        for key, value in form.items():
            parts.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n{value}'.encode())
        for key, data in files.items():
            parts.append(f'Content-Disposition: form-data; name="{key}"; filename="probe.webp"\r\n'
                         'Content-Type: image/webp\r\n\r\n'.encode() + data)
        payload = b"".join(b"--" + boundary + b"\r\n" + part + b"\r\n" for part in parts)
        return "multipart/form-data; boundary=" + boundary.decode(), payload + b"--" + boundary + b"--\r\n"


class FlowTest(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = Store(Path(root.name) / "kalender.sqlite3")
        self.store.setup(PASSWORD)
        self.now = datetime.fromisoformat("2027-12-04T22:59:59+00:00")
        self.app = Calendar(self.store, clock=lambda: self.now)
        self.visitor = Client(self.app)
        self.admin = Client(self.app)
        self.art = (Path(__file__).parents[1] / "static" / "sample-1.webp").read_bytes()

    def login(self):
        self.assertEqual(self.admin.request("/anmelden")[0], 200)
        status, headers, _ = self.admin.request("/anmelden", "POST", {"password": PASSWORD})
        self.assertEqual((status, headers["Location"]), (303, "/pflege"))
        self.assertIn("__Host-advent_admin=", headers["Set-Cookie"])
        self.assertIn("Secure", headers["Set-Cookie"])

    def settings(self):
        return self.admin.request("/pflege", "POST", SETTINGS, {"logo": self.art})

    def submit(self):
        status, _, page = self.visitor.request("/mitmachen")
        self.assertEqual(status, 200)
        token = re.search(rb'name="request" value="([a-f0-9]+)"', page)[1].decode()
        form = dict(DRAFT, email="privat@example.org", request=token, rights="1")
        for _ in range(2):
            status, headers, _ = self.visitor.request("/mitmachen", "POST", form)
            self.assertEqual((status, headers["Location"]), (303, "/mitmachen/danke"))
        self.assertIn(b'Danke', self.visitor.request("/mitmachen/danke")[2])
        entries = re.findall(rb'/pflege/eingang/([a-f0-9]{24})', self.admin.request("/pflege/eingang")[2])
        self.assertEqual(len(entries), 1)
        return "/pflege/eingang/" + entries[0].decode()

    def test_setup_submission_review_and_midnight_without_mail(self):
        self.assertIn(b'wird vorbereitet', self.visitor.request("/")[2])
        self.assertEqual(self.visitor.request("/vorschau")[0], 303)
        self.assertEqual(self.visitor.request("/mitmachen")[0], 404)
        self.login()
        self.assertEqual(self.settings()[0], 303)
        self.assertIn(b'Winter in der Nachbarschaft', self.visitor.request("/")[2])
        self.assertEqual(self.visitor.request("/logo")[2], self.art)
        self.assertIn(b'--primary:#352740', self.visitor.request("/gestaltung.css")[2])
        self.assertEqual(self.admin.request("/pflege/mailtest", "POST")[1]["Location"], "/pflege?mail=off")
        entry = self.submit()
        self.assertIn(b'privat@example.org', self.admin.request(entry)[2])
        self.assertEqual(self.visitor.request(entry)[0], 303)
        edited = dict(DRAFT, title="Ein redaktionell geprüfter Gruß")
        self.assertEqual(self.admin.request(entry, "POST", dict(edited, revision="0", action="save"))[0], 303)
        self.assertEqual(self.admin.request(entry, "POST", dict(edited, revision="1", action="assign", day="5"))[0], 303)
        self.assertEqual(self.visitor.request("/tuerchen/5")[0], 404)
        self.assertIn(edited["title"].encode(), self.admin.request("/vorschau/tuerchen/5")[2])
        publish = dict(edited, revision="1", action="publish", alt="Eine Kerze")
        result = self.admin.request("/pflege/tuerchen/5", "POST", publish, {"image": self.art})
        self.assertEqual(result[0], 303, result[2])
        self.assertEqual(self.visitor.request("/tuerchen/5?datum=2027-12-24")[0], 404)
        for path in ("/bild/5", "/static/sample-1.webp"):
            self.assertEqual(self.visitor.request(path)[0], 404)
        self.assertEqual(self.admin.request("/vorschau/bild/5")[2], self.art)
        self.assertEqual(self.admin.request("/vorschau/bild/5?datum=2027-12-04&ansicht=freigabe")[0], 404)
        self.assertEqual(self.admin.request("/vorschau/bild/5?datum=2027-12-05&ansicht=freigabe")[2], self.art)
        self.now = datetime.fromisoformat("2027-12-04T23:00:00+00:00")
        self.assertIn(b'data-today="5"', self.visitor.request("/")[2])
        public = self.visitor.request("/tuerchen/5")[2]
        self.assertIn(edited["title"].encode(), public)
        self.assertNotIn(b'privat@example.org', public)
        self.assertEqual(self.visitor.request("/bild/5")[2], self.art)
        self.assertEqual(self.visitor.request("/bild/5", "HEAD")[2], b"")
        draft = dict(edited, title="Unveröffentlichter neuer Text", revision="2", action="save")
        self.assertEqual(self.admin.request("/pflege/tuerchen/5", "POST", draft)[0], 303)
        self.assertIn(draft["title"].encode(), self.admin.request("/vorschau/tuerchen/5")[2])
        self.assertNotIn(draft["title"].encode(), self.visitor.request("/tuerchen/5")[2])
        self.assertEqual(self.admin.request("/pflege/tuerchen/5", "POST", draft)[0], 409)
        restarted = Calendar(self.store, clock=lambda: self.now)
        self.assertIn(edited["title"].encode(), Client(restarted).request("/tuerchen/5")[2])
        self.assertEqual(self.admin.request("/pflege/tuerchen/5", "POST", {"action": "withdraw", "revision": "3"})[0], 303)
        self.assertEqual(self.visitor.request("/tuerchen/5")[0], 404)
        self.assertEqual(self.visitor.request("/bild/5")[0], 404)

    def test_style_preset_header_image_and_line_art(self):
        self.login()
        result = self.admin.request("/pflege", "POST", dict(SETTINGS, style="fjord"), {"hero": self.art})
        self.assertEqual(result[0], 303, result[2])
        self.assertIn(b"--primary:#2f4d7a", self.visitor.request("/gestaltung.css")[2])
        self.assertIn(b'<option value="fjord" selected>', self.admin.request("/pflege")[2])
        self.assertIn(b'src="/kopfbild"', self.visitor.request("/")[2])
        self.assertEqual(self.visitor.request("/kopfbild")[2], self.art)
        self.assertEqual(self.admin.request("/pflege", "POST", dict(SETTINGS, remove_hero="1"))[0], 303)
        self.assertEqual(self.visitor.request("/kopfbild")[0], 404)
        self.assertIn(b'class="hero-scene"', self.visitor.request("/")[2])
        self.assertEqual(self.admin.request("/pflege", "POST", dict(SETTINGS, style="neon"))[0], 400)
        self.assertEqual(self.visitor.request("/static/winter.webp")[0], 404)

    def test_demo_doors_use_line_art_in_brand_color(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        store = Store(Path(root.name) / "demo.sqlite3")
        store.setup(PASSWORD, demo=True)
        page = Client(Calendar(store, demo=True)).request("/")[2]
        self.assertEqual(page.count(b'<span class="tile-art" aria-hidden="true"><svg class="line-art"'), 5)
        self.assertNotIn(b'src="/bild/', page)
        self.assertIn(b'data-state="future"', page)
        door = Client(Calendar(store, demo=True)).request("/tuerchen/5")[2]
        self.assertIn(b'role="img" aria-label="Eine Tasse Kakao"', door)

    def test_form_errors_protect_and_preserve_draft(self):
        self.login()
        self.assertEqual(self.admin.request("/pflege", "POST", SETTINGS, csrf=False)[0], 403)
        status, _, result = self.admin.request("/pflege", "POST", dict(SETTINGS, privacy=""))
        self.assertEqual(status, 400)
        self.assertIn(b'Winter in der Nachbarschaft', result)
        self.assertEqual(self.visitor.request("/pflege/tuerchen/5", "POST", {"action": "publish"})[0], 403)
        status, _, result = self.admin.request("/pflege/tuerchen/5", "POST", dict(DRAFT, action="publish", revision="0"), {"image": self.art})
        self.assertEqual(status, 400)
        self.assertIn(b'Alternativtext', result)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM images").fetchone()[0], 0)
        self.assertEqual(self.admin.request("/abmelden", "POST")[0], 303)
        self.assertEqual(self.admin.request("/vorschau/tuerchen/5")[0], 303)

    def test_reject_delete_and_mail_failure_are_independent(self):
        class UnconfirmedMailer:
            mode = "smtp"
            calls = 0

            def send(self):
                self.calls += 1
                return "unknown"

        self.app.mailer = UnconfirmedMailer()
        self.login()
        self.settings()
        entry = self.submit()
        self.assertEqual(self.app.mailer.calls, 1)
        self.assertIn(b'Versand nicht best', self.admin.request(entry)[2])
        self.assertEqual(self.admin.request(entry, "POST", dict(action="decline", revision="0"))[0], 303)
        self.assertIn(b'Abgelehnt', self.admin.request(entry)[2])
        self.assertEqual(self.admin.request(entry, "POST", dict(action="delete", revision="1"))[0], 303)
        self.assertEqual(self.admin.request(entry)[0], 404)

    def test_hosting_can_start_closed_before_database_setup(self):
        data_dir = self.store.filename.parent / "hosted"
        with patch.dict("os.environ", {"ADVENT_DATA_DIR": str(data_dir), "ADVENT_MAIL": "off"}):
            client = Client(create_app())
            self.assertIn(b'wird vorbereitet', client.request("/")[2])
            self.assertEqual(client.request("/pflege")[0], 503)
            Store(data_dir / "kalender.sqlite3").setup(PASSWORD)
            self.assertEqual(client.request("/pflege")[0], 303)
            self.assertEqual(client.request("/anmelden")[0], 200)

    def test_smtp_uses_each_own_connection_and_tls(self):
        settings = {"ADVENT_SMTP_HOST": "smtp.example.org", "ADVENT_MAIL_FROM": "sender@example.org",
                    "ADVENT_MAIL_TO": "redaktion@example.org", "ADVENT_SMTP_USER": "synthetisch",
                    "ADVENT_SMTP_PASSWORD": "nur-ein-test"}
        with patch("advent.mail.smtplib.SMTP") as smtp:
            self.assertEqual(Mailer("smtp", settings).send(), "accepted")
            smtp.return_value.starttls.assert_called_once()
            smtp.return_value.login.assert_called_once_with("synthetisch", "nur-ein-test")
            message = smtp.return_value.send_message.call_args.args[0]
            self.assertEqual(str(message["To"]), "redaktion@example.org")
            self.assertIn("neue Einreichung", message.get_content())
        with patch("advent.mail.smtplib.SMTP_SSL", side_effect=OSError) as smtp_ssl:
            ssl_config = dict(settings, ADVENT_SMTP_TLS="ssl", ADVENT_SMTP_HOST="anderer.example.org")
            self.assertEqual(Mailer("smtp", ssl_config).send(test=True), "unknown")
            self.assertEqual(smtp_ssl.call_args.args, ("anderer.example.org", 465))
        with self.assertRaisesRegex(ValueError, "gültige Adressen"):
            Mailer("smtp", dict(settings, ADVENT_MAIL_FROM=""))

    def test_mail_probe_and_demo_use_separate_data(self):
        path = self.store.filename.parent / "demo.sqlite3"
        store = Store(path)
        store.setup(PASSWORD, demo=True)
        visitor = Client(Calendar(store, Mailer("probe"), demo=True, secure=False))
        self.assertIn(b'Beispielkalender', visitor.request("/")[2])
        self.assertIn(b'Eine kleine Kakao-Pause', visitor.request("/tuerchen/5")[2])
        self.assertEqual(visitor.request("/tuerchen/6")[0], 404)
        self.assertEqual(Mailer("probe").send(test=True), "probe")
        with self.assertRaises(RuntimeError):
            Calendar(store)


if __name__ == "__main__":
    unittest.main()
