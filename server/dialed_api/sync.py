"""Push and pull: each user's rows are stamped with a per-user, increasing change_seq.

Push applies outbox entries in order in one transaction; each applied change takes a fresh seq. Each entry id
is recorded once handled (applied or rejected), so a replayed entry (lost response, app killed before it cleared
its outbox) is a no-op and can't overwrite a newer edit another device pushed meanwhile. Pull returns rounds with
change_seq > since, a page at a time.
"""

import json
import math
from enum import StrEnum
from typing import Annotated, Any

import fastapi
import psycopg.types.json
import psycopg_pool

from dialed_api import auth, db, models
from dialed_api.models import ChangeKind, CourseMode, PushStatus

PAGE_SIZE = 500
MAX_ID_LENGTH = 100
MAX_COURSE_NAME_LENGTH = 100
MAX_ROUND_BYTES = 20_000
HOLE_COUNTS = (9, 18)
MAX_PAR = 4
MAX_HOLE_SCORE = 20
MAX_DISTANCE = 1000
# The app is JavaScript, so a larger number couldn't round-trip (and bigint can't store past 2**63).
MAX_SAFE_INTEGER = 2**53 - 1

router = fastapi.APIRouter(prefix="/sync")


class Rejection(StrEnum):
    """Why an entry was rejected; sent back to the app."""

    UNKNOWN_KIND = "unknown kind"
    BAD_ID = "bad id"
    BAD_ROUND = "bad round"
    BAD_DATE = "bad date"
    BAD_COURSE_NAME = "bad courseName"
    BAD_COURSE = "bad course"
    BAD_HOLES = "bad holes"
    BAD_TOTALS = "bad totals"
    TOO_LARGE = "round too large"


Pool = Annotated[psycopg_pool.ConnectionPool[db.Connection], fastapi.Depends(db.request_pool)]
UserId = Annotated[str, fastapi.Depends(auth.current_user_id)]


@router.post("/push", response_model=models.PushResponse, response_model_exclude_none=True)
def push_route(body: models.PushRequest, user_id: UserId, pool: Pool) -> models.PushResponse:
    """Apply a batch of outbox entries."""
    with db.transaction(pool) as connection:
        results = apply_entries(connection, user_id=user_id, entries=body.entries)
    return models.PushResponse(results=results)


@router.get("/pull", response_model=models.PullResponse)
def pull_route(user_id: UserId, pool: Pool, since: Annotated[int, fastapi.Query(ge=0)] = 0) -> models.PullResponse:
    """Rounds changed after `since`."""
    with db.transaction(pool) as connection:
        return pull(connection, user_id=user_id, since=since)


def apply_entries(
    connection: db.Connection, user_id: str, entries: list[models.OutboxEntry]
) -> list[models.PushResult]:
    """Apply entries in order. A bad entry is rejected and skipped; the rest still apply. Call inside a transaction."""
    return [_apply_entry(connection, user_id=user_id, entry=entry) for entry in entries]


def pull(connection: db.Connection, user_id: str, since: int, limit: int = PAGE_SIZE) -> models.PullResponse:
    """The user's rounds with change_seq > since, in seq order, at most `limit` of them."""
    rows = connection.execute(
        """
        SELECT id, deleted, round, change_seq FROM rounds
        WHERE user_id = %s AND change_seq > %s ORDER BY change_seq LIMIT %s
        """,
        (user_id, since, limit + 1),
    ).fetchall()
    page = rows[:limit]

    return models.PullResponse(
        rounds=[
            models.PulledRound(id=row["id"], deleted=row["deleted"], round=None if row["deleted"] else row["round"])
            for row in page
        ],
        position=int(page[-1]["change_seq"]) if page else since,
        more=len(rows) > limit,
    )


# --- Push: validation ---


def _apply_entry(connection: db.Connection, user_id: str, entry: models.OutboxEntry) -> models.PushResult:
    rejection = validate_change(entry.change)
    result = (
        models.PushResult(id=entry.id, status=PushStatus.REJECTED, reason=rejection)
        if rejection is not None
        else models.PushResult(id=entry.id, status=PushStatus.APPLIED)
    )

    # Recorded in the same transaction as the change, so an entry is either fully handled and recorded or
    # neither. Rejected entries are recorded too, so a replay gets the same answer.
    cursor = connection.execute(
        "INSERT INTO applied_entries (user_id, entry_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (user_id, entry.id),
    )
    is_replay = cursor.rowcount == 0
    if rejection is None and not is_replay:
        apply_change(connection, user_id=user_id, change=entry.change)
    return result


def validate_change(change: dict[str, Any]) -> Rejection | None:
    """Why the change can't be applied, or None if it's valid. Mirrors the app's fake server."""
    kind = change.get("kind")
    if not _is_member(value=kind, enum=ChangeKind):
        return Rejection.UNKNOWN_KIND

    match ChangeKind(kind):
        case ChangeKind.UPSERT_ROUND:
            return validate_round(change.get("round"))
        case ChangeKind.DELETE_ROUND:
            return None if _is_id(change.get("id")) else Rejection.BAD_ID


def validate_round(round_: Any) -> Rejection | None:
    """Checks the parts of the app's Round that the server and other devices rely on."""
    if not isinstance(round_, dict):
        return Rejection.BAD_ROUND
    if len(json.dumps(round_)) > MAX_ROUND_BYTES:
        return Rejection.TOO_LARGE
    if not _is_id(round_.get("id")):
        return Rejection.BAD_ID
    if not _is_int(round_.get("date"), minimum=0):
        return Rejection.BAD_DATE

    course_name = round_.get("courseName")
    if not isinstance(course_name, str) or not 1 <= len(course_name.strip()) <= MAX_COURSE_NAME_LENGTH:
        return Rejection.BAD_COURSE_NAME

    course = round_.get("course")
    if not isinstance(course, dict) or not _is_member(value=course.get("courseMode"), enum=CourseMode):
        return Rejection.BAD_COURSE
    hole_count = course.get("holeCount")
    if hole_count not in HOLE_COUNTS or isinstance(hole_count, bool):
        return Rejection.BAD_COURSE

    holes = course.get("holes")
    if not isinstance(holes, list) or len(holes) != hole_count or not all(_is_hole(hole) for hole in holes):
        return Rejection.BAD_HOLES
    if round_.get("completed") is not True:
        return Rejection.BAD_ROUND
    if not _is_int(round_.get("totalScore"), minimum=0) or not _is_int(round_.get("differential")):
        return Rejection.BAD_TOTALS
    return None


def _is_hole(hole: Any) -> bool:
    if not isinstance(hole, dict):
        return False
    distance = hole.get("distance")
    score = hole.get("score")
    return (
        _is_int(hole.get("number"), minimum=1, maximum=18)
        and _is_int(hole.get("par"), minimum=1, maximum=MAX_PAR)
        and isinstance(distance, int | float)
        and not isinstance(distance, bool)
        and math.isfinite(distance)
        and 0 <= distance <= MAX_DISTANCE
        and (score is None or _is_int(score, minimum=1, maximum=MAX_HOLE_SCORE))
    )


def _is_member(value: Any, enum: type[StrEnum]) -> bool:
    # The isinstance check comes first because `in` on an enum raises for unhashable values like a list.
    return isinstance(value, str) and value in enum


def _is_id(value: Any) -> bool:
    return isinstance(value, str) and 1 <= len(value) <= MAX_ID_LENGTH


def _is_int(value: Any, minimum: int = -MAX_SAFE_INTEGER, maximum: int = MAX_SAFE_INTEGER) -> bool:
    """JSON true/false parse as Python bools, which are ints, so they're excluded."""
    return isinstance(value, int) and not isinstance(value, bool) and minimum <= value <= maximum


# --- Push: applying ---


def apply_change(connection: db.Connection, user_id: str, change: dict[str, Any]) -> None:
    """Apply an already-validated change, stamping the row it writes with the user's next seq."""
    match ChangeKind(change["kind"]):
        case ChangeKind.UPSERT_ROUND:
            _upsert_round(connection, user_id=user_id, round_=change["round"])
        case ChangeKind.DELETE_ROUND:
            _delete_round(connection, user_id=user_id, round_id=change["id"])


def _upsert_round(connection: db.Connection, user_id: str, round_: dict[str, Any]) -> None:
    # An upsert of a deleted row un-deletes it: the device re-sending a round means it exists again.
    course = round_["course"]
    connection.execute(
        """
        INSERT INTO rounds (user_id, id, played_at, course_mode, hole_count, course_name, total_score, differential,
                            round, deleted, change_seq)
        VALUES (%(user_id)s, %(id)s, %(played_at)s, %(course_mode)s, %(hole_count)s, %(course_name)s,
                %(total_score)s, %(differential)s, %(round)s, false, %(seq)s)
        ON CONFLICT (user_id, id) DO UPDATE SET
            played_at = excluded.played_at, course_mode = excluded.course_mode, hole_count = excluded.hole_count,
            course_name = excluded.course_name, total_score = excluded.total_score,
            differential = excluded.differential, round = excluded.round, deleted = false,
            change_seq = excluded.change_seq
        """,
        {
            "user_id": user_id,
            "id": round_["id"],
            "played_at": round_["date"],
            "course_mode": course["courseMode"],
            "hole_count": course["holeCount"],
            "course_name": round_["courseName"],
            "total_score": round_["totalScore"],
            "differential": round_["differential"],
            "round": psycopg.types.json.Jsonb(round_),
            "seq": db.next_seq(connection, user_id=user_id),
        },
    )


def _delete_round(connection: db.Connection, user_id: str, round_id: str) -> None:
    # Deleting an id the server never saw is a no-op (it was added and deleted offline), so no seq is taken.
    exists = connection.execute(
        "SELECT 1 FROM rounds WHERE user_id = %s AND id = %s", (user_id, round_id)
    ).fetchone()
    if exists is None:
        return

    connection.execute(
        "UPDATE rounds SET deleted = true, round = '{}'::jsonb, change_seq = %s WHERE user_id = %s AND id = %s",
        (db.next_seq(connection, user_id=user_id), user_id, round_id),
    )
