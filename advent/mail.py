import os
import smtplib
import ssl
from email.message import EmailMessage
from email.errors import HeaderParseError
from email.headerregistry import Address


LABELS = {
    "off": "Aus · Einreichungen erscheinen im Posteingang",
    "probe": "Probelauf · keine E-Mail verschickt",
    "pending": "Versandstatus offen",
    "accepted": "Vom Mailserver angenommen",
    "unknown": "Versand nicht bestätigt · im Kalender gespeichert",
}


class Mailer:
    def __init__(self, mode="off", environment=None):
        self.mode = mode
        self.settings = environment if environment is not None else os.environ
        if mode not in {"off", "probe", "smtp"}:
            raise ValueError("ADVENT_MAIL muss off, probe oder smtp sein.")
        if mode != "smtp":
            return
        self.host = self.settings.get("ADVENT_SMTP_HOST", "").strip()
        self.security = self.settings.get("ADVENT_SMTP_TLS", "starttls")
        self.user = self.settings.get("ADVENT_SMTP_USER", "")
        self.password = self.settings.get("ADVENT_SMTP_PASSWORD", "")
        if not self.host or self.security not in {"starttls", "ssl"} or bool(self.user) != bool(self.password):
            raise ValueError("Prüfe SMTP-Host, TLS-Modus und die beiden Anmeldedaten.")
        self.port = int(self.settings.get("ADVENT_SMTP_PORT", "465" if self.security == "ssl" else "587"))
        if not 1 <= self.port <= 65535:
            raise ValueError("Der SMTP-Port muss zwischen 1 und 65535 liegen.")
        try:
            self.sender = Address(addr_spec=self.settings.get("ADVENT_MAIL_FROM", ""))
            self.destination = Address(addr_spec=self.settings.get("ADVENT_MAIL_TO", ""))
            if not (self.sender.domain and self.destination.domain):
                raise ValueError()
        except (ValueError, HeaderParseError) as error:
            raise ValueError("Hinterlege gültige Adressen in ADVENT_MAIL_FROM und ADVENT_MAIL_TO.") from error

    def send(self, test=False, *, to=None, subject=None, text=None):
        if self.mode != "smtp":
            return self.mode
        message = EmailMessage()
        message["From"], message["To"] = self.sender, self.destination if to is None else Address(addr_spec=to)
        message["Subject"] = subject or ("Adventskalender: Versandtest" if test else "Adventskalender: neuer Beitrag")
        message.set_content(text or ("Der Versandtest wurde ausgelöst." if test else
                            "Eine neue Einreichung liegt im Posteingang deines Adventskalenders."))
        context = ssl.create_default_context()
        try:
            if self.security == "ssl":
                client = smtplib.SMTP_SSL(self.host, self.port, timeout=5, context=context)
            else:
                client = smtplib.SMTP(self.host, self.port, timeout=5)
            with client:
                if self.security == "starttls":
                    client.starttls(context=context)
                if self.user:
                    client.login(self.user, self.password)
                client.send_message(message)
        except (OSError, smtplib.SMTPException):
            return "unknown"
        return "accepted"
