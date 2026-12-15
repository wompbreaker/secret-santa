from datetime import date

import pytest

from secret_santa.mailer import SMTP_ENV_VARS, SmtpConfig, render
from secret_santa.models import Notification


def make(**overrides):
    base = dict(
        kind="assignment",
        ref_id="r1",
        to_email="ann@example.com",
        to_name="Ann",
        group_name="Office 2026",
        gift_date=date(2026, 12, 23),
        receiver_name="Bob",
    )
    return Notification(**{**base, **overrides})


def test_assignment_email_names_receiver_and_date():
    subject, body = render(make())
    assert "Office 2026" in subject
    assert "Hi Ann," in body
    assert "You are the Secret Santa for: Bob" in body
    assert "Wednesday, 23 December 2026" in body


def test_cancelled_email_does_not_mention_a_receiver():
    subject, body = render(make(kind="cancelled", receiver_name=None))
    assert "cancelled" in subject.lower()
    assert "None" not in body
    assert "Secret Santa for" not in body


def test_subject_is_single_line_even_if_group_name_is_not():
    subject, _ = render(make(group_name="Evil\r\nBcc: x@example.com"))
    assert "\n" not in subject and "\r" not in subject


def test_smtp_config_from_env():
    env = {name: "x" for name in SMTP_ENV_VARS} | {"SMTP_PORT": "587"}
    config = SmtpConfig.from_env(env)
    assert config.port == 587
    assert config.host == "x"


def test_smtp_config_reports_all_missing_variables():
    with pytest.raises(RuntimeError) as err:
        SmtpConfig.from_env({"SMTP_HOST": "h"})
    for name in ("SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"):
        assert name in str(err.value)
