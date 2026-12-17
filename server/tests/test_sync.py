from typing import Any

import psycopg
import psycopg.rows
from fastapi.testclient import TestClient

from conftest import Headers, Login, delete, entry, make_round, upsert
from dialed_api import sync


def push(client: TestClient, headers: Headers, *entries: dict[str, Any]) -> list[dict[str, Any]]:
    response = client.post("/sync/push", json={"entries": list(entries)}, headers=headers)
    assert response.status_code == 200, response.text
    results: list[dict[str, Any]] = response.json()["results"]
    return results


def pull(client: TestClient, headers: Headers, since: int = 0) -> dict[str, Any]:
    response = client.get("/sync/pull", params={"since": since}, headers=headers)
    assert response.status_code == 200, response.text
    page: dict[str, Any] = response.json()
    return page


def test_a_pushed_round_comes_back_whole_on_pull(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    round_ = make_round("r1", scores=[1, 2] * 9)

    assert push(client, alice, upsert("e1", round_)) == [{"id": "e1", "status": "applied"}]

    page = pull(client, alice)
    assert page == {"rounds": [{"id": "r1", "deleted": False, "round": round_}], "position": 1, "more": False}
    assert pull(client, alice, since=1) == {"rounds": [], "position": 1, "more": False}


def test_a_replayed_entry_is_a_no_op_even_after_a_newer_edit(client: TestClient, login: Login) -> None:
    phone = login(client, "alice")
    tablet = login(client, "alice")
    first = upsert("e1", make_round("r1", scores=[1] * 18))
    newer = upsert("e2", make_round("r1", scores=[2] * 18))

    push(client, phone, first)
    push(client, tablet, newer)
    # The phone never saw its response, so it sends the same entry again.
    assert push(client, phone, first) == [{"id": "e1", "status": "applied"}]

    rounds = pull(client, phone)["rounds"]
    assert [r["round"]["totalScore"] for r in rounds] == [36]


def test_delete_then_upsert_undeletes(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    push(client, alice, upsert("e1", make_round("r1")), delete("e2", "r1"))

    page = pull(client, alice)
    assert page["rounds"] == [{"id": "r1", "deleted": True, "round": None}]
    assert page["position"] == 2

    push(client, alice, upsert("e3", make_round("r1")))
    assert pull(client, alice, since=2)["rounds"][0]["deleted"] is False


def test_deleting_an_unknown_round_takes_no_seq(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    assert push(client, alice, delete("e1", "never-pushed")) == [{"id": "e1", "status": "applied"}]
    assert pull(client, alice) == {"rounds": [], "position": 0, "more": False}


def test_pull_pages_in_seq_order(client: TestClient, login: Login, db_connection: Any) -> None:
    alice = login(client, "alice")
    push(client, alice, *(upsert(f"e{i}", make_round(f"r{i}")) for i in range(5)))
    push(client, alice, upsert("e9", make_round("r0", scores=[2] * 18)))

    with psycopg.connect(db_connection.info.dsn, row_factory=psycopg.rows.dict_row) as connection:
        user_id = connection.execute("SELECT id FROM users").fetchone()["id"]  # type: ignore[index]
        first = sync.pull(connection, user_id=str(user_id), since=0, limit=4)
        second = sync.pull(connection, user_id=str(user_id), since=first.position, limit=4)

    assert [r.id for r in first.rounds] == ["r1", "r2", "r3", "r4"]
    assert (first.position, first.more) == (5, True)
    assert [r.id for r in second.rounds] == ["r0"]
    assert (second.position, second.more) == (6, False)


def test_invalid_entries_are_rejected_without_blocking_the_rest(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    no_holes = make_round("bad1")
    no_holes["course"]["holes"] = no_holes["course"]["holes"][:17]
    bad_mode = make_round("bad2")
    bad_mode["course"]["courseMode"] = "Beach"
    bad_score = make_round("bad3")
    bad_score["course"]["holes"][0]["score"] = 0
    unfinished = make_round("bad4") | {"completed": False}
    bool_date = make_round("bad5") | {"date": True}

    results = push(
        client,
        alice,
        upsert("e1", no_holes),
        upsert("e2", bad_mode),
        upsert("e3", bad_score),
        upsert("e4", unfinished),
        upsert("e5", bool_date),
        entry("e6", {"kind": "rename_round", "id": "r1"}),
        upsert("e7", make_round("good")),
    )

    assert [(r["status"], r.get("reason")) for r in results] == [
        ("rejected", "bad holes"),
        ("rejected", "bad course"),
        ("rejected", "bad holes"),
        ("rejected", "bad round"),
        ("rejected", "bad date"),
        ("rejected", "unknown kind"),
        ("applied", None),
    ]
    assert [r["id"] for r in pull(client, alice)["rounds"]] == ["good"]


def test_unscored_holes_and_nine_hole_rounds_are_valid(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    nine = make_round("nine", course_name="Bethpage Black", hole_count=9)
    nine["course"]["holes"][3]["score"] = None
    del nine["course"]["holes"][4]["score"]

    assert push(client, alice, upsert("e1", nine))[0]["status"] == "applied"


def test_users_cannot_see_or_overwrite_each_other(client: TestClient, login: Login) -> None:
    alice = login(client, "alice")
    bob = login(client, "bob")
    push(client, alice, upsert("e1", make_round("shared-id", scores=[1] * 18)))
    push(client, bob, upsert("e1", make_round("shared-id", scores=[3] * 18)), delete("e2", "shared-id"))

    assert [r["round"]["totalScore"] for r in pull(client, alice)["rounds"]] == [18]
    assert pull(client, bob)["rounds"] == [{"id": "shared-id", "deleted": True, "round": None}]


def test_sync_needs_a_session(client: TestClient) -> None:
    assert client.get("/sync/pull").status_code == 401
    assert client.post("/sync/push", json={"entries": []}).status_code == 401
