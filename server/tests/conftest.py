import json
import os
import pathlib
import sqlite3
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

# dialed_api.app builds a module-level app from the environment when imported (for uvicorn). Point it at an
# in-memory database so importing it here never creates a database file in the working directory.
os.environ["DATABASE_PATH"] = ":memory:"

from dialed_api import app as app_module  # noqa: E402
from dialed_api import config  # noqa: E402

Headers = dict[str, str]
Login = Callable[[TestClient, str], Headers]

COURSES_JSON = pathlib.Path(__file__).parents[2] / "src" / "utils" / "courses.json"


def make_settings(*, tmp_path: pathlib.Path, allow_dev_login: bool) -> config.Settings:
    return config.Settings(
        database_path=str(tmp_path / "dialed-test.db"),
        apple_bundle_id=config.DEFAULT_APPLE_BUNDLE_ID,
        allow_dev_login=allow_dev_login,
        apple_jwks_url="https://example.test/auth/keys",
    )


@pytest.fixture
def settings(tmp_path: pathlib.Path) -> config.Settings:
    return make_settings(tmp_path=tmp_path, allow_dev_login=True)


@pytest.fixture
def client(settings: config.Settings) -> Iterator[TestClient]:
    with TestClient(app_module.create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def db_connection(client: TestClient) -> sqlite3.Connection:
    """The app's own connection, for asserting on stored rows. Commit any write before the next request."""
    connection: sqlite3.Connection = client.app.state.connection  # type: ignore[attr-defined]
    return connection


def login(client: TestClient, name: str) -> Headers:
    """Sign in through /auth/dev and return the bearer headers for that user."""
    response = client.post("/auth/dev", json={"name": name})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['sessionKey']}"}


@pytest.fixture(name="login")
def login_fixture() -> Login:
    return login


def make_round(
    round_id: str = "r1", *, course_name: str = "Valhalla", hole_count: int = 18, scores: list[int] | None = None
) -> dict[str, Any]:
    """A completed round the way the app builds one, from the real course layouts."""
    layout = json.loads(COURSES_JSON.read_text())[course_name]
    holes = layout["holes"][:hole_count]
    scores = scores if scores is not None else [1] * hole_count
    total = sum(scores)
    par = sum(hole["par"] for hole in holes)
    return {
        "id": round_id,
        "date": 1_746_000_000_000,
        "courseName": course_name,
        "completed": True,
        "totalScore": total,
        "differential": total - par,
        "course": {
            **layout,
            "holeCount": hole_count,
            "holes": [hole | {"score": score} for hole, score in zip(holes, scores, strict=True)],
        },
    }


def entry(entry_id: str, change: dict[str, Any]) -> dict[str, Any]:
    return {"id": entry_id, "createdAt": "2026-12-17T00:00:00Z", "change": change}


def upsert(entry_id: str, round_: dict[str, Any]) -> dict[str, Any]:
    return entry(entry_id, {"kind": "upsert_round", "round": round_})


def delete(entry_id: str, round_id: str) -> dict[str, Any]:
    return entry(entry_id, {"kind": "delete_round", "id": round_id})
