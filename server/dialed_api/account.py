"""Account deletion."""

import sqlite3
from typing import Annotated

import fastapi

from dialed_api import auth, db

router = fastapi.APIRouter()


@router.delete("/account", status_code=204)
def delete_account_route(
    user_id: Annotated[str, fastapi.Depends(auth.current_user_id)],
    connection: Annotated[sqlite3.Connection, fastapi.Depends(db.request_connection)],
) -> None:
    """Delete the caller's account and everything in it."""
    with db.transaction(connection):
        delete_account(connection, user_id=user_id)


def delete_account(connection: sqlite3.Connection, user_id: str) -> None:
    """Delete the user; every table references users(id) ON DELETE CASCADE, so their rounds and sessions go too."""
    connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
