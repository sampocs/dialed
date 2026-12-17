"""Import rounds into one user's account, e.g. history recovered from a lost phone.

Usage (DATABASE_PATH set; the API's image sets it to the database on its volume):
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
import sqlite3
import sys
from dataclasses import dataclass
from typing import Any

from dialed_api import auth, config, db, sync


@dataclass(frozen=True)
class ImportSummary:
    """What an import did."""

    imported: int
    skipped_existing: int


class ImportRefused(Exception):
    """The file or the target account is not usable; nothing was written."""


def import_rounds(connection: sqlite3.Connection, *, user_id: str, rounds: list[dict[str, Any]]) -> ImportSummary:
    """Validate every round first, then apply the new ones. Call inside a transaction."""
    for round_ in rounds:
        rejection = sync.validate_round(round_)
        if rejection is not None:
            raise ImportRefused(f"round {round_.get('id')!r} is invalid: {rejection}")

    existing = {
        row["id"] for row in connection.execute("SELECT id FROM rounds WHERE user_id = ?", (user_id,))
    }
    new_rounds = [round_ for round_ in rounds if round_["id"] not in existing]
    for round_ in sorted(new_rounds, key=lambda r: r["date"]):
        sync.apply_change(connection, user_id=user_id, change={"kind": "upsert_round", "round": round_})
    return ImportSummary(imported=len(new_rounds), skipped_existing=len(rounds) - len(new_rounds))


def only_apple_user(connection: sqlite3.Connection) -> str:
    """The id of the single non-dev account; refuses when there are none or several."""
    rows = connection.execute(
        "SELECT id FROM users WHERE apple_sub NOT LIKE ?", (f"{auth.DEV_SUB_PREFIX}%",)
    ).fetchall()
    if len(rows) != 1:
        raise ImportRefused(f"expected exactly one Apple account, found {len(rows)}; pass --user-id")
    return str(rows[0]["id"])


class _DryRun(Exception):
    """Raised inside the transaction to roll a dry run back."""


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

    database_path = os.environ.get("DATABASE_PATH", config.DEFAULT_DATABASE_PATH)
    # sqlite3 would quietly create an empty database at a mistyped path.
    if not pathlib.Path(database_path).exists():
        print(f"No database at {database_path}.", file=sys.stderr)
        return 1

    connection = db.connect(database_path)
    try:
        with db.transaction(connection):
            user_id = args.user_id or only_apple_user(connection)
            summary = import_rounds(connection, user_id=user_id, rounds=rounds)
            if args.dry_run:
                raise _DryRun
    except _DryRun:
        pass
    except ImportRefused as error:
        print(f"Nothing imported: {error}", file=sys.stderr)
        return 1
    finally:
        connection.close()

    verb = "Would import" if args.dry_run else "Imported"
    print(f"{verb} {summary.imported} rounds for user {user_id}; {summary.skipped_existing} already there.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
