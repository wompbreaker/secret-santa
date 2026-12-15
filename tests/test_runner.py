import random
from datetime import UTC, date, datetime

import pytest

from secret_santa.models import Group, Notification, Participant
from secret_santa.runner import run

TODAY = date(2026, 12, 15)
NOW = datetime(2026, 12, 15, 6, 0, tzinfo=UTC)  # the daily draw time
SITE = "https://santa.example/"


class FakeDb:
    """In-memory stand-in that mimics the Supabase RPC behaviour."""

    def __init__(self):
        self.groups = {}  # id -> dict(group, status, deadline)
        self.members = {}  # group id -> [Participant]
        self.assignments = {}  # giver id -> [receiver id, notified]
        self.cancel_notified = set()
        self.confirmed = set()  # participant ids
        self.confirm_sent = set()  # participant ids
        self.mark_fails = False

    def add_group(self, gid, deadline, names, unconfirmed=()):
        """Everyone in names is confirmed; the people in unconfirmed have joined too."""
        self.groups[gid] = {
            "group": Group(gid, f"Group {gid}", date(2026, 12, 23)),
            "status": "open",
            "deadline": deadline,
        }
        self.members[gid] = [
            Participant(f"{gid}-{n}", n, f"{n}@example.com") for n in [*names, *unconfirmed]
        ]
        for n in names:
            self.confirmed.add(f"{gid}-{n}")
            self.confirm_sent.add(f"{gid}-{n}")

    def due_groups(self, today):
        return [
            g["group"]
            for g in self.groups.values()
            if g["status"] == "open" and g["deadline"] < today
        ]

    def participants(self, group_id):
        return [p for p in self.members[group_id] if p.id in self.confirmed]

    def draw_group(self, group_id, pairs):
        assert self.groups[group_id]["status"] == "open", "re-draw attempted"
        for giver, receiver in pairs:
            self.assignments[giver] = [receiver, False]
        self.groups[group_id]["status"] = "drawn"

    def cancel_group(self, group_id):
        assert self.groups[group_id]["status"] == "open"
        self.groups[group_id]["status"] = "cancelled"

    def _by_id(self, pid):
        return next(p for ms in self.members.values() for p in ms if p.id == pid)

    def pending_notifications(self):
        out = []
        for gid, info in self.groups.items():
            if info["status"] == "open":
                for p in self.members[gid]:
                    if p.id not in self.confirmed and p.id not in self.confirm_sent:
                        out.append(
                            Notification("confirm", p.id, p.email, p.username,
                                         info["group"].name, info["group"].gift_date, None,
                                         f"token-{p.id}", language="en")
                        )  # fmt: skip
        for giver, (receiver, notified) in self.assignments.items():
            if not notified:
                g, r = self._by_id(giver), self._by_id(receiver)
                gid = giver.split("-")[0]
                grp = self.groups[gid]["group"]
                out.append(
                    Notification("assignment", giver, g.email, g.username, grp.name,
                                 grp.gift_date, r.username, language="en")
                )  # fmt: skip
        for gid, info in self.groups.items():
            if info["status"] == "cancelled":
                for p in self.members[gid]:
                    if p.id in self.confirmed and p.id not in self.cancel_notified:
                        out.append(
                            Notification("cancelled", p.id, p.email, p.username,
                                         info["group"].name, info["group"].gift_date, None,
                                         language="en")
                        )  # fmt: skip
        return out

    def mark_notified(self, kind, ref_id):
        if self.mark_fails:
            raise RuntimeError("db down")
        if kind == "assignment":
            self.assignments[ref_id][1] = True
        elif kind == "confirm":
            self.confirm_sent.add(ref_id)
        else:
            self.cancel_notified.add(ref_id)


class FakeMailer:
    def __init__(self, fail_for=()):
        self.sent = []
        self.fail_for = set(fail_for)

    def send(self, to_email, subject, body):
        if to_email in self.fail_for:
            raise OSError("smtp down")
        self.sent.append((to_email, subject, body))


def run_once(db, mailer, **kw):
    kw.setdefault("now", NOW)
    return run(db, mailer, site_url=SITE, rng=random.Random(0), **kw)


def test_draws_due_group_and_emails_everyone_their_match():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["ann", "bob", "cy", "di"])

    summary = run_once(db, mailer)

    assert (summary.drawn, summary.sent, summary.failed) == (1, 4, 0)
    assert {to for to, _, _ in mailer.sent} == {
        f"{n}@example.com" for n in ("ann", "bob", "cy", "di")
    }
    for to, _, body in mailer.sent:
        me = to.split("@")[0]
        assert f"Secret Santa for: {me}\n" not in body  # nobody gets themselves


def test_group_whose_deadline_is_today_or_later_is_left_alone():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("today", TODAY, ["a", "b", "c"])
    db.add_group("later", date(2026, 12, 20), ["a", "b", "c"])

    summary = run_once(db, mailer)

    assert (summary.drawn, summary.sent) == (0, 0)
    assert mailer.sent == []


def test_too_few_participants_cancels_and_notifies_once():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["ann", "bob"])

    first = run_once(db, mailer)
    second = run_once(db, mailer)

    assert (first.cancelled, first.sent) == (1, 2)
    assert all("cancelled" in subject.lower() for _, subject, _ in mailer.sent)
    assert (second.cancelled, second.sent) == (0, 0)
    assert len(mailer.sent) == 2


def test_running_again_does_not_redraw_or_resend():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["a", "b", "c"])

    run_once(db, mailer)
    before = dict(db.assignments)
    again = run_once(db, mailer)

    assert (again.drawn, again.sent) == (0, 0)
    assert db.assignments == before
    assert len(mailer.sent) == 3


def test_failed_email_is_retried_next_run_with_the_same_match():
    db = FakeDb()
    db.add_group("g1", date(2026, 12, 14), ["a", "b", "c"])

    first = run_once(db, FakeMailer(fail_for={"b@example.com"}))
    assert (first.sent, first.failed, first.ok) == (2, 1, False)
    assignments_after_first = {k: list(v) for k, v in db.assignments.items()}

    retry_mailer = FakeMailer()
    second = run_once(db, retry_mailer)

    assert (second.drawn, second.sent, second.failed) == (0, 1, 0)
    assert [to for to, _, _ in retry_mailer.sent] == ["b@example.com"]
    receiver_before = assignments_after_first["g1-b"][0]
    assert db.assignments["g1-b"][0] == receiver_before


def test_one_broken_group_does_not_block_the_others():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("bad", date(2026, 12, 1), ["a", "b", "c"])
    db.add_group("good", date(2026, 12, 2), ["x", "y", "z"])
    original = db.draw_group

    def flaky(group_id, pairs):
        if group_id == "bad":
            raise RuntimeError("boom")
        original(group_id, pairs)

    db.draw_group = flaky

    summary = run_once(db, mailer)

    assert (summary.drawn, summary.failed, summary.sent) == (1, 1, 3)


def test_dry_run_does_not_mark_emails_as_sent():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["a", "b", "c"])

    run_once(db, mailer, mark_sent=False)
    real = FakeMailer()
    run_once(db, real)

    assert len(real.sent) == 3


def test_logs_do_not_contain_emails_or_names(caplog):
    db = FakeDb()
    db.add_group("g1", date(2026, 12, 14), ["alice", "bob", "carol"])
    # Real ids are opaque UUIDs; don't let the fake leak names through them.
    db.members["g1"] = [
        Participant(f"g1-{i}", p.username, p.email) for i, p in enumerate(db.members["g1"])
    ]
    db.confirmed = {p.id for p in db.members["g1"]}

    with caplog.at_level("INFO"):
        run_once(db, FakeMailer(fail_for={"alice@example.com"}))

    text = caplog.text
    assert "alice" not in text and "@example.com" not in text
    assert "email failed" in text


def test_mark_failure_is_reported_not_raised():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["a", "b", "c"])
    db.mark_fails = True

    summary = run_once(db, mailer)

    assert summary.failed == 3
    assert not summary.ok


@pytest.mark.parametrize("names", [["a", "b", "c"], list("abcdefgh")])
def test_every_participant_gets_exactly_one_email(names):
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), names)

    run_once(db, mailer)

    assert sorted(to for to, _, _ in mailer.sent) == sorted(f"{n}@example.com" for n in names)


def test_new_signup_gets_one_confirmation_email_with_a_link():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", TODAY, ["ann"], unconfirmed=["eve"])

    first = run_once(db, mailer)
    second = run_once(db, mailer)

    assert (first.sent, second.sent) == (1, 0)
    [(to, subject, body)] = mailer.sent
    assert to == "eve@example.com"
    assert "confirm" in subject.lower()
    assert "https://santa.example/?confirm=token-g1-eve" in body


def test_unconfirmed_participants_are_not_drawn_or_emailed_the_result():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["a", "b", "c"], unconfirmed=["eve"])
    db.confirm_sent.add("g1-eve")  # already got the confirmation email

    summary = run_once(db, mailer)

    assert (summary.drawn, summary.sent) == (1, 3)
    assert "g1-eve" not in db.assignments
    assert "eve@example.com" not in {to for to, _, _ in mailer.sent}


def test_too_few_confirmed_cancels_and_only_tells_confirmed_people():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["ann", "bob"], unconfirmed=["eve", "mal"])

    summary = run_once(db, mailer)

    assert (summary.cancelled, summary.drawn) == (1, 0)
    assert sorted(to for to, _, _ in mailer.sent) == ["ann@example.com", "bob@example.com"]


def test_group_with_only_unconfirmed_signups_sends_nothing_once_cancelled():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), [], unconfirmed=["v1", "v2", "v3"])

    summary = run_once(db, mailer)

    assert summary.cancelled == 1
    assert mailer.sent == []


def test_draw_waits_until_the_draw_hour_after_the_deadline():
    db, mailer = FakeDb(), FakeMailer()
    db.add_group("g1", date(2026, 12, 14), ["a", "b", "c"])

    early = run_once(db, mailer, now=datetime(2026, 12, 15, 5, 59, tzinfo=UTC))
    on_time = run_once(db, mailer, now=datetime(2026, 12, 15, 6, 0, tzinfo=UTC))

    assert early.drawn == 0
    assert on_time.drawn == 1
