"""Account deletion."""

from typing import Annotated

import fastapi
import psycopg_pool

from dialed_api import auth, db

router = fastapi.APIRouter()


@router.delete("/account", status_code=204)
def delete_account_route(
    user_id: Annotated[str, fastapi.Depends(auth.current_user_id)],
    pool: Annotated[psycopg_pool.ConnectionPool[db.Connection], fastapi.Depends(db.request_pool)],
) -> None:
    """Delete the caller's account and everything in it."""
    with db.transaction(pool) as connection:
        delete_account(connection, user_id=user_id)


def delete_account(connection: db.Connection, user_id: str) -> None:
    """Delete the user; every table references users(id) ON DELETE CASCADE, so their rounds and sessions go too."""
    connection.execute("DELETE FROM users WHERE id = %s", (user_id,))
