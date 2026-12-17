"""The Postgres connection pool, transactions and migrations.

Each request borrows a connection for one transaction. A push locks the user's row while it takes change_seqs
(`next_seq`), so one user's pushes are serialised and a lower seq can never commit after a higher one is visible.
"""

import contextlib
import pathlib
import re
from collections.abc import Iterator

import fastapi
import psycopg
import psycopg.rows
import psycopg_pool

MIGRATIONS_DIR = pathlib.Path(__file__).parent / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{4})_.+\.sql$")
# Any constant works; it only has to be the same for every process that migrates this database.
_MIGRATION_LOCK_KEY = 4_206_920_251

Connection = psycopg.Connection[psycopg.rows.DictRow]


def open_pool(database_url: str) -> psycopg_pool.ConnectionPool[Connection]:
    """A small pool: the app runs one uvicorn worker on a hobby plan."""
    return psycopg_pool.ConnectionPool(
        database_url,
        min_size=1,
        max_size=5,
        kwargs={"row_factory": psycopg.rows.dict_row},
        open=True,
    )


@contextlib.contextmanager
def transaction(pool: psycopg_pool.ConnectionPool[Connection]) -> Iterator[Connection]:
    """One transaction on a pooled connection: commits on success, rolls back if the block raises."""
    with pool.connection() as connection, connection.transaction():
        yield connection


def migrate(connection: Connection, migrations_dir: pathlib.Path = MIGRATIONS_DIR) -> None:
    """Apply each `NNNN_*.sql` not yet recorded in schema_migrations, all in one transaction."""
    with connection.transaction():
        # Two containers starting at once (a deploy overlapping the old one) must not both migrate.
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK_KEY,))
        connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version integer PRIMARY KEY)")
        applied = {row["version"] for row in connection.execute("SELECT version FROM schema_migrations")}

        for number, path in _migrations(migrations_dir):
            if number in applied:
                continue
            connection.execute(path.read_text())  # type: ignore[call-overload]
            connection.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (number,))


def next_seq(connection: Connection, user_id: str) -> int:
    """Take the user's next change_seq, locking their row until the transaction ends."""
    row = connection.execute(
        "UPDATE users SET last_seq = last_seq + 1 WHERE id = %s RETURNING last_seq",
        (user_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"user {user_id} does not exist")
    return int(row["last_seq"])


def request_pool(request: fastapi.Request) -> psycopg_pool.ConnectionPool[Connection]:
    """FastAPI dependency: the app's connection pool."""
    pool: psycopg_pool.ConnectionPool[Connection] = request.app.state.pool
    return pool


def _migrations(migrations_dir: pathlib.Path) -> list[tuple[int, pathlib.Path]]:
    matches = [(_MIGRATION_NAME.match(path.name), path) for path in migrations_dir.iterdir()]
    return sorted((int(match.group(1)), path) for match, path in matches if match)
