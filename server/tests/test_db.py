import pathlib

import psycopg
import psycopg.rows
import pytest

from conftest import TEST_DATABASE_URL
from dialed_api import db


def connect() -> db.Connection:
    assert TEST_DATABASE_URL is not None
    return psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=psycopg.rows.dict_row)


def test_migrate_applies_every_migration_once() -> None:
    with connect() as connection:
        db.migrate(connection)
        db.migrate(connection)
        versions = [row["version"] for row in connection.execute("SELECT version FROM schema_migrations")]

    assert versions == [1]


def test_a_failing_migration_applies_nothing(tmp_path: pathlib.Path) -> None:
    (tmp_path / "0001_ok.sql").write_text("CREATE TABLE ok (id int)")
    (tmp_path / "0002_broken.sql").write_text("CREATE TABLE broken (")

    with connect() as connection:
        with pytest.raises(psycopg.errors.SyntaxError):
            db.migrate(connection, migrations_dir=tmp_path)
        exists = connection.execute("SELECT to_regclass('ok') AS t").fetchone()

    assert exists is not None and exists["t"] is None


def test_next_seq_counts_up_per_user() -> None:
    with connect() as connection:
        db.migrate(connection)
        for user_id, sub in (("00000000-0000-0000-0000-00000000000a", "a"), ("00000000-0000-0000-0000-00000000000b", "b")):
            connection.execute("INSERT INTO users (id, apple_sub) VALUES (%s, %s)", (user_id, sub))

        seqs = [
            db.next_seq(connection, user_id=user_id)
            for user_id in ("00000000-0000-0000-0000-00000000000a",) * 2 + ("00000000-0000-0000-0000-00000000000b",)
        ]
        with pytest.raises(LookupError):
            db.next_seq(connection, user_id="00000000-0000-0000-0000-000000000000")

    assert seqs == [1, 2, 1]
