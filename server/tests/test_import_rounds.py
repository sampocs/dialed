import importlib.util
import json
import pathlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from conftest import TEST_DATABASE_URL, Login, make_round

SCRIPT = pathlib.Path(__file__).parents[1] / "scripts" / "import_rounds.py"
_spec = importlib.util.spec_from_file_location("import_rounds", SCRIPT)
assert _spec is not None and _spec.loader is not None
import_rounds = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(import_rounds)


def run(monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path, rounds: list[dict[str, Any]], *args: str) -> int:
    path = tmp_path / "rounds.json"
    path.write_text(json.dumps(rounds))
    monkeypatch.setenv("DATABASE_URL", TEST_DATABASE_URL or "")
    monkeypatch.setattr("sys.argv", ["import_rounds.py", str(path), *args])
    exit_code: int = import_rounds.main()
    return exit_code


def apple_user(client: TestClient, db_connection: Any) -> dict[str, str]:
    """A non-dev account, as Sign in with Apple creates one."""
    session = client.post("/auth/dev", json={"name": "phone"}).json()
    db_connection.execute("UPDATE users SET apple_sub = 'apple-sub' WHERE id = %s", (session["userId"],))
    return {"Authorization": f"Bearer {session['sessionKey']}"}


def test_imported_rounds_reach_the_device_once(
    client: TestClient, login: Login, db_connection: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    phone = apple_user(client, db_connection)
    login(client, "maestro")  # dev accounts don't count for --only-user
    rounds = [make_round("old1"), make_round("old2", course_name="Erin Hills")]

    assert run(monkeypatch, tmp_path, rounds, "--only-user") == 0
    assert run(monkeypatch, tmp_path, rounds, "--only-user") == 0

    pulled = client.get("/sync/pull", headers=phone).json()
    assert sorted(r["id"] for r in pulled["rounds"]) == ["old1", "old2"]
    assert pulled["position"] == 2


def test_dry_run_and_invalid_files_write_nothing(
    client: TestClient, db_connection: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    phone = apple_user(client, db_connection)
    broken = make_round("bad") | {"totalScore": "lots"}

    assert run(monkeypatch, tmp_path, [make_round("old1")], "--only-user", "--dry-run") == 0
    assert run(monkeypatch, tmp_path, [make_round("old1"), broken], "--only-user") == 1

    assert client.get("/sync/pull", headers=phone).json()["rounds"] == []


def test_only_user_refuses_when_the_account_is_ambiguous(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    assert run(monkeypatch, tmp_path, [make_round("old1")], "--only-user") == 1
