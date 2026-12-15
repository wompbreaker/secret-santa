"""Email rendering and delivery."""

import os
import smtplib
import ssl
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import quote

from .models import DEFAULT_LANGUAGE, Notification

SMTP_ENV_VARS = ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM")

# Email texts per language (Serbian is written in Latin script). A participant's
# language is chosen on the site when they join. The "confirm" texts must stay
# identical to the ones in supabase/functions/send-confirmation/index.ts:
# tests/test_mailer.py checks that they haven't drifted.
TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "confirm_subject": "Confirm your Secret Santa signup",
        "confirm_body": (
            "Hi,\n\n"
            "Someone signed up this email address for a Secret Santa group. "
            "If it was you, open this link to confirm, or you won't be included "
            "in the draw:\n\n"
            "{link}\n\n"
            "If it wasn't you, ignore this email: you won't hear from us again "
            "about this signup.\n"
        ),
        "assignment_subject": "Your Secret Santa match for {group}",
        "assignment_body": (
            "Hi {name},\n\n"
            'Signups for "{group}" are closed and the draw is done.\n\n'
            "You are the Secret Santa for: {receiver}\n\n"
            "Gifts will be presented on {when}.\n"
            "{budget_line}"
            "Remember: keep it a secret!\n"
        ),
        "budget_line": "Suggested budget: {budget}\n",
        "cancelled_subject": "Secret Santa cancelled: {group}",
        "cancelled_body": (
            "Hi {name},\n\n"
            'Unfortunately "{group}" has been cancelled: fewer than 3 people '
            "signed up before the deadline, so there was nobody to draw from.\n\n"
            "Ask the organizer to set up a new group with a later deadline.\n"
        ),
    },
    "sr": {
        "confirm_subject": "Potvrdite prijavu za Tajnog Deda Mraza",
        "confirm_body": (
            "Zdravo,\n\n"
            "Neko je prijavio ovu e-adresu za grupu Tajnog Deda Mraza. "
            "Ako ste to bili vi, otvorite ovaj link da potvrdite prijavu, inače "
            "nećete biti uključeni u izvlačenje:\n\n"
            "{link}\n\n"
            "Ako to niste bili vi, ignorišite ovu poruku: nećete više dobijati "
            "poruke o ovoj prijavi.\n"
        ),
        "assignment_subject": "Tajni Deda Mraz: vaše izvlačenje za {group}",
        "assignment_body": (
            "Zdravo {name},\n\n"
            'Prijave za grupu "{group}" su zatvorene i izvlačenje je završeno.\n\n'
            "Vi ste Tajni Deda Mraz za: {receiver}\n\n"
            "Datum uručivanja poklona: {when}\n"
            "{budget_line}"
            "Zapamtite: čuvajte tajnu!\n"
        ),
        "budget_line": "Predloženi budžet: {budget}\n",
        "cancelled_subject": "Tajni Deda Mraz je otkazan: {group}",
        "cancelled_body": (
            "Zdravo {name},\n\n"
            'Nažalost, grupa "{group}" je otkazana: pre isteka roka se prijavilo '
            "manje od 3 osobe, pa nije bilo iz koga da se izvlači.\n\n"
            "Zamolite organizatora da napravi novu grupu sa kasnijim rokom.\n"
        ),
    },
}

# Spelled out (not strftime) so the text doesn't depend on the server's locale.
WEEKDAYS = {
    "en": ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"),
    "sr": ("ponedeljak", "utorak", "sreda", "četvrtak", "petak", "subota", "nedelja"),
}
MONTHS = {
    "en": (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ),  # fmt: skip
    "sr": (
        "januar",
        "februar",
        "mart",
        "april",
        "maj",
        "jun",
        "jul",
        "avgust",
        "septembar",
        "oktobar",
        "novembar",
        "decembar",
    ),  # fmt: skip
}


class Mailer(Protocol):
    def send(self, to_email: str, subject: str, body: str) -> None: ...


def confirm_link(site_url: str, token: str) -> str:
    return f"{site_url.rstrip('/')}/?confirm={quote(token, safe='')}"


def format_date(day: date, language: str) -> str:
    """ "Wednesday, 23 December 2026" or "sreda, 23. decembar 2026"."""
    weekday = WEEKDAYS[language][day.weekday()]
    month = MONTHS[language][day.month - 1]
    dot = "." if language == "sr" else ""
    return f"{weekday}, {day.day}{dot} {month} {day.year}"


def render(notification: Notification, *, site_url: str) -> tuple[str, str]:
    """Return (subject, body) for a notification, in the participant's language."""
    language = notification.language if notification.language in TEXTS else DEFAULT_LANGUAGE
    texts = TEXTS[language]

    if notification.kind == "confirm":
        # Goes to addresses nobody has verified yet, so it contains nothing that was
        # typed in by whoever signed the address up: no group name, no username.
        if not notification.confirm_token:
            raise ValueError("confirm notification without a token")
        link = confirm_link(site_url, notification.confirm_token)
        return texts["confirm_subject"], texts["confirm_body"].format(link=link)

    # Group names are user input; keep them on one line so they are safe in a header.
    group = " ".join(notification.group_name.split())

    if notification.kind == "assignment":
        budget = " ".join((notification.budget or "").split())
        budget_line = texts["budget_line"].format(budget=budget) if budget else ""
        subject = texts["assignment_subject"].format(group=group)
        body = texts["assignment_body"].format(
            name=notification.to_name,
            group=group,
            receiver=notification.receiver_name,
            when=format_date(notification.gift_date, language),
            budget_line=budget_line,
        )
    else:
        subject = texts["cancelled_subject"].format(group=group)
        body = texts["cancelled_body"].format(name=notification.to_name, group=group)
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
