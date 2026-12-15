import logging

import pytest

from secret_santa import cli
from secret_santa.runner import Summary


def test_missing_supabase_env_exits_with_usage_error(monkeypatch, capsys):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_KEY", raising=False)
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--dry-run"])
    assert exit_info.value.code == 2
    assert "SUPABASE_URL" in capsys.readouterr().err


def test_missing_smtp_env_exits_with_usage_error(monkeypatch, capsys):
    monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    for name in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exit_info:
        cli.main([])
    assert exit_info.value.code == 2
    assert "SMTP_HOST" in capsys.readouterr().err


def test_request_urls_are_not_logged(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://x.supabase.co")
    monkeypatch.setenv("SUPABASE_SERVICE_KEY", "k")
    monkeypatch.setattr(cli, "SupabaseDb", lambda url, key: object())
    monkeypatch.setattr(cli, "run", lambda *a, **kw: Summary())

    root, httpx_logger = logging.getLogger(), logging.getLogger("httpx")
    saved = root.level, httpx_logger.level
    root.setLevel(logging.INFO)  # as the real CLI would; pytest's handlers make basicConfig a no-op
    httpx_logger.setLevel(logging.NOTSET)
    try:
        cli.main(["--dry-run"])
        assert not httpx_logger.isEnabledFor(logging.INFO)
    finally:
        root.setLevel(saved[0])
        httpx_logger.setLevel(saved[1])
