import hmac
import re
import secrets
from email import policy
from email.parser import BytesParser
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

from .data import Problem


MAX_FORM = 2 * 1024 * 1024 + 128 * 1024
NOT_FOUND = "404 Not Found"


class Request:
    def __init__(self, environ, secure):
        self.environ = environ
        self.path = environ.get("PATH_INFO") or "/"
        self.method = environ.get("REQUEST_METHOD", "GET")
        self.query = parse_qs(environ.get("QUERY_STRING", ""))
        self.cookies = SimpleCookie()
        try:
            self.cookies.load(environ.get("HTTP_COOKIE", ""))
        except CookieError:
            self.cookies.clear()
        prefix = "__Host-" if secure else ""
        self.form_cookie = prefix + "advent_form"
        self.session_cookie = prefix + "advent_admin"
        self.member_cookie = prefix + "advent_member"
        self.member = None
        self.csrf = self.cookie(self.form_cookie)
        self.set_csrf = not re.fullmatch(r"[a-zA-Z0-9_-]{43}", self.csrf)
        if self.set_csrf:
            self.csrf = secrets.token_urlsafe(32)
        self.admin_session = self.cookie(self.session_cookie)
        self.admin = False

    def cookie(self, name):
        return self.cookies[name].value if name in self.cookies else ""

    def option(self, name, default=""):
        return self.query.get(name, [default])[0]

    def form(self, maximum=MAX_FORM):
        try:
            size = int(self.environ.get("CONTENT_LENGTH") or "0")
            if not 0 <= size <= maximum:
                raise Problem("Das Formular oder Bild ist zu groß.", "413 Payload Too Large")
            media = self.environ.get("CONTENT_TYPE", "")
            body = self.environ["wsgi.input"].read(size)
            if media.startswith("application/x-www-form-urlencoded"):
                form = {key: items[0] for key, items in parse_qs(body.decode(), max_num_fields=40).items()}
                files = {}
            elif media.startswith("multipart/form-data;") and not re.search(r"[\r\n]", media):
                form, files = {}, {}
                message = BytesParser(policy=policy.default).parsebytes(b"Content-Type: " + media.encode("ascii") + b"\r\n\r\n" + body)
                parts = list(message.iter_parts())
                if message.defects or not 1 <= len(parts) <= 40:
                    raise ValueError()
                for part in parts:
                    name = part.get_param("name", header="Content-Disposition")
                    value = part.get_payload(decode=True)
                    if part.get_content_disposition() != "form-data" or not name or not isinstance(value, bytes):
                        raise ValueError()
                    if part.get_filename() is not None:
                        files[name] = value
                    else:
                        form[name] = value.decode()
            else:
                raise ValueError()
        except (ValueError, KeyError) as error:
            raise Problem("Das Formular konnte nicht gelesen werden.") from error
        token = form.get("csrf", "").encode()
        if self.set_csrf or not hmac.compare_digest(token, self.csrf.encode()):
            raise Problem("Das Formular ist abgelaufen. Lade die Seite neu und versuche es erneut.", "403 Forbidden")
        return form, files


def cookie(name, value, secure, lifetime=None, same_site="Strict"):
    result = f"{name}={value}; Path=/; HttpOnly; SameSite={same_site}"
    if lifetime is not None:
        result += f"; Max-Age={lifetime}"
    return result + ("; Secure" if secure else "")


def redirect(path, *headers):
    return "303 See Other", "text/plain; charset=utf-8", b"", [("Location", path), *headers]


def html(body, status="200 OK"):
    return status, "text/html; charset=utf-8", body.encode(), []


def missing():
    return Problem("Diese Seite ist nicht verfügbar.", NOT_FOUND)
