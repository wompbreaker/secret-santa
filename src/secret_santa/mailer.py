"""Email rendering and delivery."""

import os
import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote

from .models import Notification

SMTP_ENV_VARS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")


class Mailer(Protocol):
    def send(self, to_email: str, subject: str, body: str) -> None: ...


def confirm_link(site_url: str, token: str) -> str:
    return f"{site_url.rstrip('/')}/?confirm={quote(token, safe='')}"


def render(notification: Notification, *, site_url: str) -> tuple[str, str]:
    """Return (subject, body) for a notification."""
    if notification.kind == "confirm":
        # Goes to addresses nobody has verified yet, so it contains nothing that was
        # typed in by whoever signed the address up: no group name, no username.
        if not notification.confirm_token:
            raise ValueError("confirm notification without a token")
        subject = "Confirm your Secret Santa signup"
        body = (
            "Hi,\n\n"
            "Someone signed up this email address for a Secret Santa group. "
            "If it was you, open this link to confirm, or you won't be included "
            "in the draw:\n\n"
            f"{confirm_link(site_url, notification.confirm_token)}\n\n"
            "If it wasn't you, ignore this email: you won't hear from us again "
            "about this signup.\n"
        )
        return subject, body

    # Group names are user input; keep them on one line so they are safe in a header.
    group = " ".join(notification.group_name.split())
    when = (
        f"{notification.gift_date:%A}, {notification.gift_date.day} {notification.gift_date:%B %Y}"
    )

    if notification.kind == "assignment":
        subject = f"Your Secret Santa match for {group}"
        budget = " ".join((notification.budget or "").split())
        budget_line = f"Suggested budget: {budget}\n" if budget else ""
        body = (
            f"Hi {notification.to_name},\n\n"
            f'Signups for "{group}" are closed and the draw is done.\n\n'
            f"You are the Secret Santa for: {notification.receiver_name}\n\n"
            f"Gifts will be presented on {when}.\n"
            f"{budget_line}"
            "Remember: keep it a secret!\n"
        )
    else:
        subject = f"Secret Santa cancelled: {group}"
        body = (
            f"Hi {notification.to_name},\n\n"
            f'Unfortunately "{group}" has been cancelled: fewer than 3 people '
            "signed up before the deadline, so there was nobody to draw from.\n\n"
            "Ask the organizer to set up a new group with a later deadline.\n"
        )
    return subject, body


@dataclass(frozen=True)
class SmtpConfig:
    host: str
    port: int
    user: str
    password: str
    sender: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> SmtpConfig:
        env = os.environ if env is None else env
        missing = [name for name in SMTP_ENV_VARS if not env.get(name)]
        if missing:
            raise RuntimeError(f"missing environment variables: {', '.join(missing)}")
        return cls(
            host=env["SMTP_HOST"],
            port=int(env["SMTP_PORT"]),
            user=env["SMTP_USER"],
            password=env["SMTP_PASSWORD"],
            sender=env["SMTP_FROM"],
        )


class SmtpMailer:
    def __init__(self, config: SmtpConfig) -> None:
        self._config = config

    def send(self, to_email: str, subject: str, body: str) -> None:
        cfg = self._config
        message = EmailMessage()
        message["From"] = cfg.sender
        message["To"] = to_email
        message["Subject"] = subject
        message.set_content(body)

        context = ssl.create_default_context()
        if cfg.port == 465:
            with smtplib.SMTP_SSL(cfg.host, cfg.port, context=context, timeout=30) as smtp:
                smtp.login(cfg.user, cfg.password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(cfg.host, cfg.port, timeout=30) as smtp:
                smtp.starttls(context=context)
                smtp.login(cfg.user, cfg.password)
                smtp.send_message(message)


class DryRunMailer:
    """Prints emails instead of sending them. Local use only: output contains names."""

    def send(self, to_email: str, subject: str, body: str) -> None:
        print(f"--- would send to {to_email}\nSubject: {subject}\n\n{body}")
