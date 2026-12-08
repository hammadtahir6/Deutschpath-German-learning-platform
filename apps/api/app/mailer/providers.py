"""Email senders. SMTP works with most providers (your own domain mailbox, Brevo, Resend, SendGrid, Gmail app password...)."""
import smtplib
import ssl
from email.message import EmailMessage
from typing import Protocol


class EmailSender(Protocol):
    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None: ...


class SmtpSender:
    def __init__(self, host: str, port: int, user: str, password: str, from_addr: str, security: str = "starttls"):
        self.host, self.port, self.user, self.password, self.from_addr, self.security = host, port, user, password, from_addr, security

    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.from_addr, to, subject
        msg.set_content(text)
        if html:
            msg.add_alternative(html, subtype="html")
        smtp = smtplib.SMTP_SSL(self.host, self.port, timeout=15) if self.security == "ssl" else smtplib.SMTP(self.host, self.port, timeout=15)
        with smtp as s:
            if self.security == "starttls":
                s.starttls(context=ssl.create_default_context())
            if self.user:
                s.login(self.user, self.password)
            s.send_message(msg)


class ConsoleSender:
    """Development only: prints the email, including its link, to the API terminal. Refused in production."""
    def send(self, to: str, subject: str, text: str, html: str | None = None) -> None:
        print(f"\n===== DEV EMAIL to {to} =====\nSubject: {subject}\n\n{text}\n===== END DEV EMAIL =====\n", flush=True)
