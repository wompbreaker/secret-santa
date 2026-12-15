"""Orchestration: draw for groups whose deadline has passed, then send the emails.

The emails are confirmation links for new signups, matches, and cancellations. Only
participants who confirmed their email are drawn or told about a cancellation.

Safe to run as often as you like. The draw is stored before any email is sent, and
each email is marked as sent individually, so a crashed or partly failed run is
simply resumed by the next one without redoing the draw or resending mail.

Logging deliberately avoids names and email addresses: GitHub Actions logs of a
public repository are public.
"""

import logging
import random
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from datetime import date as date_type
from typing import Protocol

from .draw import MIN_PARTICIPANTS, make_assignments
from .mailer import Mailer, render
from .models import Group, Notification, Participant

log = logging.getLogger(__name__)

# Groups are drawn at this hour (UTC) the morning after their signup deadline. The gap
# leaves people who join late on the deadline day time to confirm their email.
DRAW_HOUR_UTC = 6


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
    site_url: str,
    now: datetime | None = None,
    rng: random.Random | None = None,
    mark_sent: bool = True,
) -> Summary:
    """Process due groups, then send every pending email.

    A group is due from DRAW_HOUR_UTC on the day after its signup deadline. Emails
    include confirmation links to site_url.

    With mark_sent=False emails are not marked as sent (used by --dry-run, where the
    mailer only prints), so a later real run still delivers them.
    """
    now = now or datetime.now(UTC)
    # due_groups returns groups whose deadline is before this date.
    draw_cutoff = (now.astimezone(UTC) - timedelta(hours=DRAW_HOUR_UTC)).date()
    summary = Summary()

    for group in db.due_groups(draw_cutoff):
        try:
            _process_group(db, group, rng, summary)
        except Exception as exc:
            summary.failed += 1
            log.error("group %s: could not process (%s)", group.id, type(exc).__name__)

    for notification in db.pending_notifications():
        try:
            subject, body = render(notification, site_url=site_url)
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
        log.info("group %s: cancelled (%d confirmed participants)", group.id, len(participants))
        return

    pairs = make_assignments([p.id for p in participants], rng)
    db.draw_group(group.id, pairs)
    summary.drawn += 1
    log.info("group %s: drawn (%d confirmed participants)", group.id, len(participants))
