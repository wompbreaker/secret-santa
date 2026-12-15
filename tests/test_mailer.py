from datetime import date
from pathlib import Path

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


SITE = "https://santa.example/"


def test_assignment_email_names_receiver_and_date():
    subject, body = render(make(), site_url=SITE)
    assert "Office 2026" in subject
    assert "Hi Ann," in body
    assert "You are the Secret Santa for: Bob" in body
    assert "Wednesday, 23 December 2026" in body


def test_assignment_email_includes_the_budget_when_there_is_one():
    _, body = render(make(budget="20 EUR"), site_url=SITE)
    assert "Suggested budget: 20 EUR\n" in body


def test_assignment_email_without_a_budget_has_no_budget_line():
    _, body = render(make(), site_url=SITE)
    assert "budget" not in body.lower()


def test_budget_stays_on_one_line():
    _, body = render(make(budget="20\nBcc: x"), site_url=SITE)
    assert "Suggested budget: 20 Bcc: x\n" in body


def test_cancelled_email_does_not_mention_a_receiver():
    subject, body = render(make(kind="cancelled", receiver_name=None), site_url=SITE)
    assert "cancelled" in subject.lower()
    assert "None" not in body
    assert "Secret Santa for" not in body


def test_subject_is_single_line_even_if_group_name_is_not():
    subject, _ = render(make(group_name="Evil\r\nBcc: x@example.com"), site_url=SITE)
    assert "\n" not in subject and "\r" not in subject


def confirm(**overrides):
    return make(
        **{"kind": "confirm", "receiver_name": None, "confirm_token": "tok-123"} | overrides
    )


def test_confirm_email_contains_the_link():
    subject, body = render(confirm(), site_url="https://u.github.io/santa")
    assert "confirm" in subject.lower()
    assert "https://u.github.io/santa/?confirm=tok-123\n" in body


def test_confirm_email_contains_nothing_the_signup_typed_in():
    # It goes to an address nobody has verified, so it must not carry attacker text.
    subject, body = render(
        confirm(group_name="Payroll: log in at evil.example", to_name="IT desk"), site_url=SITE
    )
    for text in (subject, body):
        assert "evil.example" not in text
        assert "IT desk" not in text


def test_confirm_link_escapes_the_token():
    _, body = render(confirm(confirm_token="a&b=c d"), site_url=SITE)
    assert "?confirm=a%26b%3Dc%20d" in body


def test_edge_function_sends_the_same_confirmation_email():
    # supabase/functions/send-confirmation/index.ts has its own copy of this email.
    source = (
        Path(__file__).parents[1] / "supabase/functions/send-confirmation/index.ts"
    ).read_text()
    subject, body = render(confirm(confirm_token="tok-123"), site_url=SITE)
    assert f'"{subject}"' in source
    for line in body.splitlines():
        if line and "?confirm=" not in line:
            assert f'"{line}"' in source, line


def test_confirm_without_token_is_an_error():
    with pytest.raises(ValueError):
        render(confirm(confirm_token=None), site_url=SITE)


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
