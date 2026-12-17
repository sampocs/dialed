from typing import Any

from fastapi.testclient import TestClient

from conftest import Login, make_round, upsert


def test_delete_account_removes_only_that_users_data(client: TestClient, login: Login, db_connection: Any) -> None:
    alice = login(client, "alice")
    bob = login(client, "bob")
    for headers in (alice, bob):
        client.post("/sync/push", json={"entries": [upsert("e1", make_round("r1"))]}, headers=headers)

    assert client.delete("/account", headers=alice).status_code == 204

    counts = {
        table: db_connection.execute(f"SELECT COUNT(*) AS n FROM {table}").fetchone()["n"]
        for table in ("users", "sessions", "rounds", "applied_entries")
    }
    assert counts == {"users": 1, "sessions": 1, "rounds": 1, "applied_entries": 1}
    assert client.get("/sync/pull", headers=alice).status_code == 401
    assert client.get("/sync/pull", headers=bob).status_code == 200


def test_signing_in_after_deleting_starts_fresh(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    client.post("/sync/push", json={"entries": [upsert("e1", make_round("r1"))]}, headers=alice)
    client.delete("/account", headers=alice)

    again = login(client, "alice")
    assert client.get("/sync/pull", headers=again).json()["rounds"] == []


def test_delete_account_without_a_bearer_is_a_401(client: TestClient) -> None:
    assert client.delete("/account").status_code == 401
