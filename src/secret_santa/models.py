"""Plain data types shared by the database client, runner and mailer."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

NotificationKind = Literal["confirm", "assignment", "cancelled"]

DEFAULT_LANGUAGE = "sr"


@dataclass(frozen=True)
class Group:
    id: str
    name: str
    gift_date: date


@dataclass(frozen=True)
class Participant:
    id: str
    username: str
    email: str


@dataclass(frozen=True)
class Notification:
    """One email that still has to be sent."""

    kind: NotificationKind
    ref_id: str  # giver id for "assignment", participant id for "confirm" and "cancelled"
    to_email: str
    to_name: str
    group_name: str
    gift_date: date
    receiver_name: str | None  # only set for "assignment"
    confirm_token: str | None = None  # only set for "confirm"
    budget: str | None = None  # e.g. "20 EUR"; only set for "assignment", and optional
    language: str = DEFAULT_LANGUAGE  # "sr" or "en": chosen on the site when joining
