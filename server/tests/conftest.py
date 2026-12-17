import json
import os
import pathlib
from collections.abc import Callable, Iterator
from typing import Any

import psycopg
import psycopg.rows
import pytest
from fastapi.testclient import TestClient

from dialed_api import app as app_module
from dialed_api import config

Headers = dict[str, str]
Login = Callable[[TestClient, str], Headers]

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
COURSES_JSON = pathlib.Path(__file__).parents[2] / "src" / "utils" / "courses.json"



def make_settings(*, allow_dev_login: bool) -> config.Settings:
    assert TEST_DATABASE_URL is not None
    return config.Settings(
        database_url=TEST_DATABASE_URL,
        apple_bundle_id=config.DEFAULT_APPLE_BUNDLE_ID,
        allow_dev_login=allow_dev_login,
        apple_jwks_url="https://example.test/auth/keys",
    )


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    if TEST_DATABASE_URL is not None:
        return
    skip = pytest.mark.skip(reason="TEST_DATABASE_URL is not set")
    for item in items:
        item.add_marker(skip)


@pytest.fixture(autouse=True)
def empty_database() -> None:
    """Each test starts from an empty schema; the app's startup migrates it."""
    if TEST_DATABASE_URL is None:
        return
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True) as connection:
        connection.execute("DROP SCHEMA public CASCADE")
        connection.execute("CREATE SCHEMA public")


@pytest.fixture
def settings() -> config.Settings:
    return make_settings(allow_dev_login=True)


@pytest.fixture
def client(settings: config.Settings) -> Iterator[TestClient]:
    with TestClient(app_module.create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def db_connection(client: TestClient) -> Iterator[psycopg.Connection[psycopg.rows.DictRow]]:
    """A separate autocommit connection, for asserting on stored rows."""
    assert TEST_DATABASE_URL is not None
    with psycopg.connect(TEST_DATABASE_URL, autocommit=True, row_factory=psycopg.rows.dict_row) as connection:
        yield connection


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
