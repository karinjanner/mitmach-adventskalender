import io
import re
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from PIL import Image, PngImagePlugin

from advent.app import Calendar
from advent.data import Store, normalize_artwork
from advent.mail import Mailer
from test_flow import Client, PASSWORD, SETTINGS


SYNTHETIC = dict(title="Winteraktion für draußen", text="Eine erfundene Anleitung für ein Winterspiel.",
                 author="Winterkreis", website="https://example.org/profil", alt="Fenster im Winter",
                 offer="Optionaler weiterer Workshop", target="Nachbarschaften", facts="Drei erfundene Spielideen",
                 conditions="Keine Anmeldung nötig", rights="1", accept_rules="1", link_label="Ideen herunterladen")
PDF = b"%PDF-1.6\nsynthetic test document\n%%EOF\n"


def token(page, prefix):
    found = re.search(prefix.encode() + rb'#token=([A-Za-z0-9_-]{43})', page)
    if not found:
        raise AssertionError(page[:1000])
    return found[1].decode()


class CommunityFlow(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.store = Store(Path(root.name) / "demo.sqlite3")
        self.store.setup(PASSWORD, demo=True)
        self.now = datetime.fromisoformat("2027-12-05T10:00:00+00:00")
        self.app = Calendar(self.store, Mailer("probe"), demo=True, secure=False, clock=lambda: self.now)
        self.admin = Client(self.app)
        self.visitor = Client(self.app)
        self.art = (Path(__file__).parents[1] / "static" / "sample-3.webp").read_bytes()
        self.settings = dict(SETTINGS, participation="both", rules="Wir teilen eigene Ideen.", reserved="24", statistics="1", mail_signups="1",
                             embed_origin="https://community.example.org")
        self.admin.request("/anmelden")
        self.assertEqual(self.admin.request("/anmelden", "POST", {"password": PASSWORD})[0], 303)
        self.assertEqual(self.admin.request("/pflege", "POST", self.settings)[0], 303)

    def member(self, email="probe@example.org", name="Beispielperson"):
        client = Client(self.app)
        client.request("/mitmachen/konto")
        status, _, page = client.request("/mitmachen/konto", "POST", {"name": name, "email": email})
        self.assertEqual(status, 200)
        access = token(page, "/zugang")
        client.request("/zugang")
        self.assertIn(email.encode(), client.request("/zugang/vorschau", "POST", {"token": access})[2])
        status, headers, _ = client.request("/zugang", "POST", {"token": access})
        self.assertEqual((status, headers["Location"]), (303, "/mitmachen/mein-tuerchen"))
        self.assertEqual(client.request("/zugang", "POST", {"token": access})[0], 410)
        return client

    def reserve(self, client, day):
        status, headers, page = client.request("/mitmachen/mein-tuerchen", "POST", {"day": str(day), "accept_rules": "1"})
        self.assertEqual(status, 303, page)
        return headers["Location"]

    def post(self, client, path, action, revision, additions=None, files=None):
        return client.request(path, "POST", dict(additions or {}, action=action, revision=str(revision)), files)

    def decision(self, path, revision, action, **changes):
        form = dict(decision=action, gift="1", access="1", offer="1", **changes)
        status, _, preview = self.post(self.admin, path, "review_preview", revision, form)
        self.assertEqual(status, 200, preview)
        self.assertIn(b'Entscheidung und R', preview)
        status, headers, body = self.post(self.admin, path, "review_confirm", revision, form)
        self.assertEqual(status, 303, body)
        return headers

    def row(self, path):
        with self.store.connect() as db:
            return self.app.contributions.get(db, path.rsplit('/', 1)[1])

    def test_self_service_correction_release_and_date_swap(self):
        member = self.member()
        other = self.member("zweite@example.org", "Zweite Person")
        available = member.request("/mitmachen/mein-tuerchen")[2]
        self.assertNotIn(b'value="24"', available)
        first = self.reserve(member, 6)
        self.assertEqual(other.request("/mitmachen/mein-tuerchen", "POST", {"day":"6", "accept_rules":"1"})[0], 409)
        second = self.reserve(other, 7)
        self.assertEqual(other.request(first)[0], 404)
        result = self.post(member, first, "submit", 0, SYNTHETIC, {"image": self.art, "download": PDF})
        self.assertEqual(result[0], 303, result[2])
        self.assertEqual(member.request(first + "/datei")[2], PDF)
        self.assertEqual(other.request(first + "/datei")[0], 404)
        self.assertEqual(self.visitor.request("/datei/6")[0], 404)
        self.decision(first, 1, "correction", feedback="Bitte ergänze den Ablauf.")
        self.assertIn(b'Bitte erg', member.request(first)[2])
        revised = dict(SYNTHETIC, text="Neu: Zwei Proberunden genügen.")
        self.assertEqual(self.post(member, first, "submit", 2, revised)[0], 303)
        self.assertEqual(self.post(member, first, "save", 3, dict(revised, text="Späterer Entwurf"))[0], 303)
        self.decision(first, 4, "approve", feedback="Danke für deinen Beitrag.")
        self.assertEqual(self.visitor.request("/tuerchen/6?datum=2027-12-10")[0], 404)
        self.assertEqual(self.admin.request("/vorschau/datei/6?datum=2027-12-06&ansicht=freigabe")[2], PDF)
        public = self.admin.request("/vorschau/tuerchen/6?datum=2027-12-06&ansicht=freigabe")[2]
        self.assertIn(b'Neu: Zwei', public)
        self.assertNotIn(b'Sp\xc3\xa4terer Entwurf', public)
        self.assertNotIn(b'probe@example.org', public)
        self.assertIn(b'https://example.org/profil', public)
        key = self.row(second)["id"] + ':' + str(self.row(second)["revision"])
        self.assertEqual(self.post(self.admin, first, "move", 5, dict(day="7", swap=key))[0], 409)
        self.assertEqual(self.post(self.admin, first, "move", 5, dict(day="7", swap=key, confirm_swap="1"))[0], 303)
        self.assertEqual((self.row(first)["day"], self.row(second)["day"]), (7, 6))
        self.assertEqual(self.admin.request("/vorschau/datei/7?datum=2027-12-07&ansicht=freigabe")[2], PDF)
        self.decision(first, 6, "date")
        self.assertIn(b'Fassungsverlauf', self.admin.request(first)[2])
        self.assertEqual(self.admin.request("/pflege", "POST", dict(self.settings, archive_until="2028-01-06"))[0], 303)
        self.assertEqual(self.admin.request("/vorschau/datei/7?datum=2028-01-06&ansicht=freigabe")[0], 200)
        self.assertEqual(self.admin.request("/vorschau/datei/7?datum=2028-01-07&ansicht=freigabe")[0], 404)
        self.assertEqual(self.post(self.admin, first, "delete", 7)[0], 400)
        self.assertEqual(self.post(self.admin, first, "delete", 7, {"confirm_delete":"1"})[0], 303)
        self.assertEqual(self.admin.request(first)[0], 404)
        self.assertEqual(self.admin.request("/vorschau/datei/7?datum=2027-12-07&ansicht=freigabe")[0], 404)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM images").fetchone()[0], 0)

    def test_controlled_application_and_editor_grant_with_late_confirmation(self):
        self.assertEqual(self.admin.request("/pflege", "POST", dict(self.settings, participation="application"))[0], 303)
        member = self.member()
        path = self.reserve(member, 0)
        self.assertIsNone(self.row(path)["day"])
        proposal = dict(SYNTHETIC, link="https://example.org/beitrag", text="", text_help="1")
        self.assertEqual(self.post(member, path, "submit", 0, proposal)[0], 303)
        self.decision(path, 1, "approve", day="9")
        self.assertEqual((self.row(path)["day"], self.row(path)["status"]), (9, "draft"))
        self.assertEqual(self.admin.request('/vorschau/tuerchen/9?datum=2027-12-09&ansicht=freigabe')[0], 404)
        result = self.admin.request("/pflege/beitraege", "POST", {"day":"8", "email":"eingeladen@example.org", "name":"Gast"})
        editorial = result[1]["Location"]
        self.assertEqual(self.post(self.admin, editorial, "save", 0, dict(SYNTHETIC, rights=""), {"image":self.art, "download":PDF})[0], 303)
        self.decision(editorial, 1, "approve", waive="1")
        self.assertTrue(self.row(editorial)["permission_pending"])
        self.assertEqual(self.post(self.admin, editorial, "grant", 2)[0], 303)
        invited = self.member("eingeladen@example.org", "Gast")
        self.assertEqual(invited.request("/mitmachen/mein-tuerchen")[1]["Location"], editorial)
        self.assertEqual(self.post(invited, editorial, "submit", 4, SYNTHETIC)[0], 303)
        self.decision(editorial, 5, "approve")
        self.assertFalse(self.row(editorial)["permission_pending"])
        self.assertEqual(invited.request("/konto", "POST", {"action":"set_password", "password": PASSWORD, "again": PASSWORD})[0], 303)
        again = Client(self.app)
        again.request("/mitmachen/konto")
        self.assertEqual(again.request("/mitmachen/konto", "POST", {"action":"password", "email":"eingeladen@example.org", "password":PASSWORD})[0], 303)
        self.assertEqual(again.request("/mitmachen/mein-tuerchen")[1]["Location"], editorial)

    def test_text_alone_can_be_reviewed_and_released(self):
        member = self.member()
        path = self.reserve(member, 6)
        draft = dict(title="Ein Gruß aus der Nachbarschaft", text="Heute schreiben wir einander einen freundlichen Satz.",
                     rights="1", accept_rules="1")
        self.assertEqual(self.post(member, path, "submit", 0, dict(draft, text=""))[0], 400)
        self.assertEqual(self.post(member, path, "submit", 0, draft)[0], 303)
        self.assertIn(b'Beitrag gepr', self.admin.request(path)[2])
        self.assertNotIn(b'name="access"', self.admin.request(path)[2])
        self.assertNotIn(b'name="offer" value="1"', self.admin.request(path)[2])
        form = dict(decision="approve", gift="1")
        self.assertEqual(self.post(self.admin, path, "review_preview", 1, form)[0], 200)
        self.assertEqual(self.post(self.admin, path, "review_confirm", 1, form)[0], 303)
        status, _, page = self.admin.request("/vorschau/tuerchen/6?datum=2027-12-06&ansicht=freigabe")
        self.assertEqual(status, 200)
        self.assertIn(draft["text"].encode(), page)
        self.assertNotIn(b'probe@example.org', page)
        self.assertNotIn(b'freebie', page.lower())

    def test_image_or_file_alone_with_relevant_checks(self):
        image_owner = self.member("bild@example.org")
        file_owner = self.member("datei@example.org")
        image_day, file_day = self.reserve(image_owner, 6), self.reserve(file_owner, 7)
        minimal = dict(title="Kleiner Beitrag", rights="1", accept_rules="1")
        self.assertEqual(self.post(image_owner, image_day, "submit", 0, minimal, {"image": self.art})[0], 303)
        approved = dict(decision="approve", gift="1")
        self.assertEqual(self.post(self.admin, image_day, "review_preview", 1, approved)[0], 400)
        image = dict(minimal, alt="Winterhaus")
        self.assertEqual(self.post(image_owner, image_day, "submit", 1, image)[0], 303)
        self.assertEqual(self.post(self.admin, image_day, "review_confirm", 2, approved)[0], 303)
        self.assertEqual(self.post(file_owner, file_day, "submit", 0, minimal, {"download": PDF})[0], 303)
        self.assertEqual(self.post(self.admin, file_day, "review_preview", 1, approved)[0], 400)
        self.assertEqual(self.post(self.admin, file_day, "review_confirm", 1, dict(approved, access="1"))[0], 303)
        file = self.admin.request("/vorschau/datei/7?datum=2027-12-07&ansicht=freigabe")
        self.assertEqual(file[2], PDF)
        self.assertIn('filename="beitrag.pdf"', file[1]["Content-Disposition"])

    def test_signups_statistical_consent_and_embed(self):
        client = self.visitor
        status, headers, _ = client.request("/einbettung")
        self.assertEqual(status, 200)
        self.assertNotIn("X-Frame-Options", headers)
        self.assertIn("frame-ancestors https://community.example.org", headers["Content-Security-Policy"])
        self.assertEqual(client.request("/")[1]["X-Frame-Options"], "DENY")
        status, _, page = client.request("/kalender-mails", "POST", {"email":"list@example.org", "advent":"1", "newsletter":"1"})
        self.assertEqual(status, 200)
        self.assertNotIn(b'list@example.org', self.admin.request("/pflege/verteiler?liste=advent")[2])
        confirmation = token(page, "/kalender-mails/bestaetigen")
        status, _, page = client.request("/kalender-mails/bestaetigen", "POST", {"token":confirmation})
        self.assertEqual(status, 200)
        export = self.admin.request("/pflege/verteiler?liste=advent")[2]
        undo = token(export, "/kalender-mails/abmelden")
        self.assertEqual(client.request("/kalender-mails/abmelden", "POST", {"token":undo})[0], 200)
        self.assertNotIn(b'list@example.org', self.admin.request("/pflege/verteiler?liste=advent")[2])
        self.assertIn(b'list@example.org', self.admin.request("/pflege/verteiler?liste=newsletter")[2])
        event = dict(event="door_view", day="5", browser="a"*32)
        self.assertEqual(client.request("/kalender-ereignis", "POST", event)[0], 400)
        self.assertEqual(client.request("/kalender-ereignis", "POST", dict(event, consent="1"))[0], 200)
        self.assertIn(b'1 Ereignisse', self.admin.request("/pflege/statistik")[2])

    def test_image_metadata_is_not_copied(self):
        raw = io.BytesIO()
        info = PngImagePlugin.PngInfo()
        info.add_text("Owner", "synthetic private metadata")
        Image.new("RGB", (2800, 40)).save(raw, "PNG", pnginfo=info)
        with Image.open(io.BytesIO(normalize_artwork(raw.getvalue()))) as image:
            self.assertEqual(image.width, 2400)
            self.assertNotIn("exif", image.info)
            self.assertNotIn("Owner", image.info)
