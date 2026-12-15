"""Command line entry point: `secret-santa` (also what the GitHub Action runs)."""

import argparse
import logging
import os
import sys
from collections.abc import Sequence

from .db import SupabaseDb
from .mailer import DryRunMailer, SmtpConfig, SmtpMailer
from .runner import run


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="secret-santa",
        description=(
            "Email confirmation links to new participants, draw names for groups whose "
            "signup deadline has passed, and email the results."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "print emails instead of sending them and do not mark them as sent. "
            "The draw itself is still stored. Prints names and addresses: run locally only."
        ),
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # httpx logs every request URL at INFO; keep those out of (public) Actions logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)

    try:
        url = os.environ["SUPABASE_URL"]
        key = os.environ["SUPABASE_SERVICE_KEY"]
        site_url = os.environ["SITE_URL"]
    except KeyError as exc:
        parser.exit(2, f"error: missing environment variable {exc.args[0]}\n")
    if not site_url.startswith(("https://", "http://")):
        parser.exit(2, "error: SITE_URL must be the site's full address, like https://...\n")
    try:
        mailer = DryRunMailer() if args.dry_run else SmtpMailer(SmtpConfig.from_env())
    except RuntimeError as exc:
        parser.exit(2, f"error: {exc}\n")

    summary = run(SupabaseDb(url, key), mailer, site_url=site_url, mark_sent=not args.dry_run)
    print(
        f"drawn={summary.drawn} cancelled={summary.cancelled} "
        f"emails={summary.sent} failures={summary.failed}"
    )
    if not summary.ok:
        sys.exit(1)
