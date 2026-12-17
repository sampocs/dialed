"""Wire shapes: camelCase on the wire, snake_case in Python."""

from enum import StrEnum
from typing import Any

import pydantic
import pydantic.alias_generators

MAX_PUSH_ENTRIES = 100


class ChangeKind(StrEnum):
    """The kinds of change a device can push."""

    UPSERT_ROUND = "upsert_round"
    DELETE_ROUND = "delete_round"


class CourseMode(StrEnum):
    """Where a round was played; the app writes these exact strings."""

    INDOOR = "Indoor"
    OUTDOOR = "Outdoor"


class PushStatus(StrEnum):
    """What the server did with a pushed entry."""

    APPLIED = "applied"
    REJECTED = "rejected"


class WireModel(pydantic.BaseModel):
    """Base for every request and response body."""

    model_config = pydantic.ConfigDict(alias_generator=pydantic.alias_generators.to_camel, populate_by_name=True)


class OutboxEntry(WireModel):
    """One queued change from a device's outbox."""

    id: str
    created_at: str
    # Left as a dict and validated by hand in sync.py, so one bad change rejects its entry, not the request.
    change: dict[str, Any]


class PushRequest(WireModel):
    """A batch of outbox entries, oldest first."""

    entries: list[OutboxEntry] = pydantic.Field(max_length=MAX_PUSH_ENTRIES)


class PushResult(WireModel):
    """The outcome for one pushed entry."""

    id: str
    status: PushStatus
    reason: str | None = None


class PushResponse(WireModel):
    """One result per pushed entry, in order."""

    results: list[PushResult]


class PulledRound(WireModel):
    """A round row: the app's whole round JSON, or null once deleted."""

    id: str
    deleted: bool
    round: dict[str, Any] | None


class PullResponse(WireModel):
    """A page of rounds changed after `since`."""

    rounds: list[PulledRound]
    position: int
    more: bool


class AppleSignInRequest(WireModel):
    """The identity token from Sign in with Apple, plus the email the credential carried (first sign-in only)."""

    identity_token: str
    email: str | None = None


class DevSignInRequest(WireModel):
    """Local-only sign-in by name."""

    name: str = pydantic.Field(min_length=1, max_length=200)


class SignInResponse(WireModel):
    """A new session for the signed-in user."""

    session_key: str
    user_id: str
    email: str | None


class HealthResponse(WireModel):
    """Liveness."""

    ok: bool
