"""Import rounds into one user's account, e.g. history recovered from a lost phone.

Usage (DATABASE_URL set, e.g. through `railway run --service api`):
    uv run python scripts/import_rounds.py rounds.json --user-id <uuid>
    uv run python scripts/import_rounds.py rounds.json --only-user     # the one Apple account, if there is just one
    uv run python scripts/import_rounds.py rounds.json --only-user --dry-run
    railway ssh --service api -- uv run --no-sync python scripts/import_rounds.py - --only-user < rounds.json

The file is a JSON list of the app's Round objects. Each goes through the same validation and change_seq path as a
push, so every signed-in device pulls it on its next sync. A round whose id the account already has (live or
deleted) is skipped, so running the import twice changes nothing.
"""

import argparse
import json
import os
import pathlib
import sys
from dataclasses import dataclass
from typing import Any

import psycopg
import psycopg.rows

from dialed_api import auth, db, sync


@dataclass(frozen=True)
class ImportSummary:
    """What an import did."""

    imported: int
    skipped_existing: int


class ImportRefused(Exception):
    """The file or the target account is not usable; nothing was written."""


def import_rounds(connection: db.Connection, *, user_id: str, rounds: list[dict[str, Any]]) -> ImportSummary:
    """Validate every round first, then apply the new ones. Call inside a transaction."""
    for round_ in rounds:
        rejection = sync.validate_round(round_)
        if rejection is not None:
            raise ImportRefused(f"round {round_.get('id')!r} is invalid: {rejection}")

    existing = {
        row["id"] for row in connection.execute("SELECT id FROM rounds WHERE user_id = %s", (user_id,))
    }
    new_rounds = [round_ for round_ in rounds if round_["id"] not in existing]
    for round_ in sorted(new_rounds, key=lambda r: r["date"]):
        sync.apply_change(connection, user_id=user_id, change={"kind": "upsert_round", "round": round_})
    return ImportSummary(imported=len(new_rounds), skipped_existing=len(rounds) - len(new_rounds))


def only_apple_user(connection: db.Connection) -> str:
    """The id of the single non-dev account; refuses when there are none or several."""
    rows = connection.execute(
        "SELECT id FROM users WHERE apple_sub NOT LIKE %s", (f"{auth.DEV_SUB_PREFIX}%",)
    ).fetchall()
    if len(rows) != 1:
        raise ImportRefused(f"expected exactly one Apple account, found {len(rows)}; pass --user-id")
    return str(rows[0]["id"])


def main() -> int:
    """Parse arguments, import in one transaction, and print what happened."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", help="a JSON file, or - to read standard input")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--user-id")
    target.add_argument("--only-user", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="roll back instead of committing")
    args = parser.parse_args()

    rounds = json.loads(sys.stdin.read() if args.file == "-" else pathlib.Path(args.file).read_text())
    if not isinstance(rounds, list):
        print("The file must hold a JSON list of rounds.", file=sys.stderr)
        return 1

    with psycopg.connect(os.environ["DATABASE_URL"], row_factory=psycopg.rows.dict_row) as connection:
        try:
            with connection.transaction() as transaction:
                user_id = args.user_id or only_apple_user(connection)
                summary = import_rounds(connection, user_id=user_id, rounds=rounds)
                if args.dry_run:
                    raise psycopg.Rollback(transaction)
        except ImportRefused as error:
            print(f"Nothing imported: {error}", file=sys.stderr)
            return 1

    verb = "Would import" if args.dry_run else "Imported"
    print(f"{verb} {summary.imported} rounds for user {user_id}; {summary.skipped_existing} already there.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
