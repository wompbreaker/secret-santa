"""Orchestration: draw for groups whose deadline has passed, then send the emails.

Safe to run as often as you like. The draw is stored before any email is sent, and
each email is marked as sent individually, so a crashed or partly failed run is
simply resumed by the next one without redoing the draw or resending mail.

Logging deliberately avoids names and email addresses: GitHub Actions logs of a
public repository are public.
"""

import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime
from datetime import date as date_type
from typing import Protocol

from .draw import MIN_PARTICIPANTS, make_assignments
from .mailer import Mailer, render
from .models import Group, Notification, Participant

log = logging.getLogger(__name__)


class Database(Protocol):
    def due_groups(self, today: date_type) -> list[Group]: ...
    def participants(self, group_id: str) -> list[Participant]: ...
    def draw_group(self, group_id: str, pairs: list[tuple[str, str]]) -> None: ...
    def cancel_group(self, group_id: str) -> None: ...
    def pending_notifications(self) -> list[Notification]: ...
    def mark_notified(self, kind: str, ref_id: str) -> None: ...


@dataclass
class Summary:
    drawn: int = 0
    cancelled: int = 0
    sent: int = 0
    failed: int = 0

    @property
    def ok(self) -> bool:
        return self.failed == 0


def run(
    db: Database,
    mailer: Mailer,
    *,
    today: date_type | None = None,
    rng: random.Random | None = None,
    mark_sent: bool = True,
) -> Summary:
    """Process due groups, then send every pending email.

    With mark_sent=False emails are not marked as sent (used by --dry-run, where the
    mailer only prints), so a later real run still delivers them.
    """
    today = today or datetime.now(UTC).date()
    summary = Summary()

    for group in db.due_groups(today):
        try:
            _process_group(db, group, rng, summary)
        except Exception as exc:
            summary.failed += 1
            log.error("group %s: could not process (%s)", group.id, type(exc).__name__)

    for notification in db.pending_notifications():
        try:
            subject, body = render(notification)
            mailer.send(notification.to_email, subject, body)
            if mark_sent:
                db.mark_notified(notification.kind, notification.ref_id)
            summary.sent += 1
        except Exception as exc:
            summary.failed += 1
            log.error(
                "%s %s: email failed (%s)",
                notification.kind,
                notification.ref_id,
                type(exc).__name__,
            )

    return summary


def _process_group(db: Database, group: Group, rng: random.Random | None, summary: Summary) -> None:
    participants = db.participants(group.id)
    if len(participants) < MIN_PARTICIPANTS:
        db.cancel_group(group.id)
        summary.cancelled += 1
        log.info("group %s: cancelled (%d participants)", group.id, len(participants))
        return

    pairs = make_assignments([p.id for p in participants], rng)
    db.draw_group(group.id, pairs)
    summary.drawn += 1
    log.info("group %s: drawn (%d participants)", group.id, len(participants))
