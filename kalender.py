import argparse
import getpass
import os
from pathlib import Path
from wsgiref.simple_server import make_server

from advent.app import Calendar
from advent.data import Problem, Store
from advent.mail import Mailer
from advent.web import html


ROOT = Path(__file__).resolve().parent


def production_store():
    return Store(Path(os.environ.get("ADVENT_DATA_DIR", ROOT / "data")) / "kalender.sqlite3")


def create_app():
    """WSGI-Einstieg für einen Produktionsserver mit HTTPS vor der App."""
    store = production_store()
    mailer = Mailer(os.environ.get("ADVENT_MAIL", "off"))
    calendar = None

    def application(environ, start_response):
        nonlocal calendar
        if calendar is None and store.configured():
            calendar = Calendar(store, mailer)
        if calendar is not None:
            return calendar(environ, start_response)
        path = environ.get("PATH_INFO") or "/"
        status = "200 OK" if path == "/" else "503 Service Unavailable"
        _, kind, body, _ = html('<!doctype html><html lang="de"><meta charset="utf-8">'
                                '<title>Adventskalender</title><h1>Der Adventskalender wird vorbereitet</h1>'
                                '<p>Schau später wieder vorbei.</p></html>')
        start_response(status, [("Content-Type", kind), ("Content-Length", str(len(body))),
                                ("Cache-Control", "no-store"), ("X-Robots-Tag", "noindex")])
        return [b"" if environ.get("REQUEST_METHOD") == "HEAD" else body]

    return application


def main():
    parser = argparse.ArgumentParser(description="Mitmach-Adventskalender einrichten oder lokal öffnen.")
    parser.add_argument("--demo", action="store_true", help="Beispielkalender mit Testdatum und simulierten Mails")
    parser.add_argument("--einrichten", action="store_true", help="Pflegepasswort setzen oder ersetzen")
    parser.add_argument("--port", type=int, default=8765, help="Lokaler Port, Standard 8765")
    args = parser.parse_args()
    store = Store(ROOT / "data" / "demo.sqlite3") if args.demo else production_store()
    os.umask(0o077)
    if args.einrichten or not store.filename.is_file():
        password = getpass.getpass("Neues Pflegepasswort (mindestens 14 Zeichen): ")
        if password != getpass.getpass("Pflegepasswort wiederholen: "):
            parser.error("Die beiden Eingaben stimmen nicht überein.")
        try:
            store.setup(password, demo=args.demo)
        except Problem as error:
            parser.error(str(error))
        if args.einrichten:
            print("Pflegepasswort gespeichert.")
            return
    mailer = Mailer("probe" if args.demo else "off")
    app = Calendar(store, mailer, demo=args.demo, secure=False)
    with make_server("127.0.0.1", args.port, app) as httpd:
        print(f"Kalender: http://127.0.0.1:{args.port}/", flush=True)
        print(f"Pflege:   http://127.0.0.1:{args.port}/pflege", flush=True)
        print("Beenden mit Strg+C.", flush=True)
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
