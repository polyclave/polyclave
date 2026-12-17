"""Tests for folders, tags, archive and saved briefs (Phase 7.0).

The rules are tested without a database. The API tests need PostgreSQL: set COUNCIL_TEST_DATABASE_URL
to an empty database you can throw away (they are skipped otherwise), for example
  COUNCIL_TEST_DATABASE_URL=postgresql://postgres@/council_test?host=/tmp&port=5433
"""

import os

import pytest

from council import app as council_app
from council.library import (Refused, can_file, can_see, chain, clean_tags, effective_rules, folder_settings,
                             merge_tags)

from test_app import AUTH, KEY, gateway

SEATS = [
    {"role": "Architecture", "model": "a", "keeps": "nothing"},
    {"role": "Regulatory", "model": "b", "keeps": "unconfirmed"},
    {"role": "Economics", "model": "c", "keeps": "55 days"},
    {"role": "Red team", "model": "d", "keeps": "nothing"},
]
ROLES = [s["role"] for s in SEATS]


def tree(**over):
    f = {
        "top": {"id": "top", "parent_id": None, "name": "Tensor", "owner": "web:mars", "visibility": "shared",
                "seats": None, "zero_retention": False, "confidential": False, "archived_at": None},
        "mid": {"id": "mid", "parent_id": "top", "name": "Patents", "owner": "web:mars", "visibility": "shared",
                "seats": ["Architecture", "Regulatory", "Red team"], "zero_retention": False, "confidential": False,
                "archived_at": None},
        "low": {"id": "low", "parent_id": "mid", "name": "Claims", "owner": "web:ana", "visibility": "shared",
                "seats": None, "zero_retention": True, "confidential": False, "archived_at": None},
    }
    for k, v in over.items():
        f[k].update(v)
    return f


def test_rules_narrow_down_the_path():
    f = tree()
    assert effective_rules(chain(f, "top"), SEATS)["seats"] == ROLES
    assert effective_rules(chain(f, "mid"), SEATS)["seats"] == ["Architecture", "Regulatory", "Red team"]
    r = effective_rules(chain(f, "low"), SEATS)
    assert r["seats"] == ["Architecture", "Red team"] and r["zero_retention"] and r["limited"]
    assert r["path"] == "Tensor › Patents › Claims"
    # a sub-folder cannot widen what a parent allows
    f = tree(low={"seats": ["Economics"], "zero_retention": False})
    assert effective_rules(chain(f, "low"), SEATS)["seats"] == []
    assert effective_rules([], SEATS)["path"] == "Unfiled"


def test_private_and_confidential():
    f = tree(top={"visibility": "private"})
    assert can_see(chain(f, "low"), "web:mars") and not can_see(chain(f, "low"), "web:ana")
    f = tree(mid={"confidential": True})
    assert can_see(chain(f, "low"), "web:ana")
    assert not can_file(chain(f, "low"), "web:ana") and can_file(chain(f, "low"), "web:mars")
    assert can_file([], "web:anyone")
    with pytest.raises(Refused):
        chain(f, "nope")


def test_settings_and_tags():
    st = folder_settings({"name": "  Market   notes ", "seats": ROLES}, ROLES)
    assert st["name"] == "Market notes" and st["seats"] is None and st["visibility"] == "private"
    assert folder_settings({"name": "x", "seats": ["Red team", "Architecture"]}, ROLES)["seats"] == ["Architecture", "Red team"]
    assert st["color"] == "cobalt" and folder_settings({"name": "x", "color": "teal"}, ROLES)["color"] == "teal"
    for bad in ({"name": ""}, {"name": "x", "seats": []}, {"name": "x", "seats": ["Nobody"]}, {"name": "x", "visibility": "all"},
                {"name": "x", "color": "#ff0000"}):
        with pytest.raises(Refused):
            folder_settings(bad, ROLES)
    assert clean_tags([" stable  coin ", "Stable coin", "<b>", "q3"]) == ["stable coin", "b", "q3"]
    assert merge_tags(["a", "B"], ["b", "c"], ["A"]) == ["B", "c"]


# ------------------------------------------------------------------ the API, against PostgreSQL

DB = os.environ.get("COUNCIL_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DB, reason="set COUNCIL_TEST_DATABASE_URL to run the database tests")


@pytest.fixture()
def db_client(tmp_path, monkeypatch):
    import psycopg
    from fastapi.testclient import TestClient
    with psycopg.connect(DB, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS council_drafts, council_runs, council_folders CASCADE")
    cfg = tmp_path / "council.yaml"
    cfg.write_text(
        "seats:\n"
        "  - {model: seat-a, role: Architecture, keeps: nothing, prompt: Review the design.}\n"
        "  - {model: seat-b, role: Red team, keeps: nothing, prompt: Assume it fails.}\n"
        "  - {model: seat-c, role: Market, keeps: 55 days, prompt: Who buys it.}\n"
        "clerk: {model: clerk-model, prompt: Sum up.}\n"
        "limits: {seatMaxTokens: 300, clerkMaxTokens: 400, retryMaxTokens: 800, timeoutSeconds: 5,"
        " maxBriefChars: 1000, concurrentRuns: 1}\n")
    monkeypatch.setattr(council_app, "CONFIG_PATH", str(cfg))
    transport, calls = gateway()
    settings = council_app.Settings.__new__(council_app.Settings)
    settings.api_key, settings.gateway_url, settings.gateway_key, settings.database_url = KEY, "http://gateway", "gw-key", DB
    settings.config = council_app.load_config(str(cfg))
    app = council_app.create_app(settings=settings, transport=transport)
    with TestClient(app) as client:
        yield client, calls


def convene(client, user, folder=None, text="Should we file the patent now?"):
    r = client.post("/v1/runs", headers=AUTH, json={"messages": [{"role": "user", "content": text}],
                                                   "user": user, "folder_id": folder, "tags": ["patents"]})
    if r.status_code != 200:
        return r.status_code, None
    done = [ln for ln in r.text.split("\n\n") if ln.startswith("event: done")]
    import json
    return 200, json.loads(done[0].split("data: ", 1)[1])["id"]


@needs_db
def test_folders_end_to_end(db_client):
    client, calls = db_client
    mars, ana = {"user": "web:mars"}, {"user": "web:ana"}
    top = client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "Tensor", "visibility": "shared",
                                                                       "color": "graphite"}).json()["id"]
    zr = client.post("/v1/folders", headers=AUTH, params=mars,
                     json={"name": "Claims", "parent_id": top, "visibility": "shared", "zero_retention": True,
                           "confidential": True}).json()["id"]
    mine = client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "Private notes"}).json()["id"]
    assert client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "tensor"}).status_code == 409

    # a run in the zero-retention folder reaches only the seats that keep nothing
    calls.clear()
    status, rid = convene(client, "web:mars", zr)
    assert status == 200
    models = {c["model"] for c in calls}
    assert "seat-c" not in models and {"seat-a", "seat-b"} <= models
    rec = client.get(f"/v1/runs/{rid}", headers=AUTH, params=mars).json()
    assert rec["folder_id"] == zr and rec["tags"] == ["patents"]
    assert rec["rules"]["seats"] == ["Architecture", "Red team"] and rec["rules"]["path"] == "Tensor › Claims"
    listed = client.get("/v1/runs", headers=AUTH, params={**mars, "folder": zr}).json()["runs"][0]
    assert {"role": "Architecture", "model": "seat-a", "lean": "agree"} in listed["lean_seats"]

    # confidential: only the owner files there; a private folder is invisible to others
    assert convene(client, "web:ana", zr)[0] == 403
    assert convene(client, "web:ana", mine)[0] == 404
    _, unfiled = convene(client, "web:ana")
    status, private_run = convene(client, "web:mars", mine)
    assert client.get(f"/v1/runs/{private_run}", headers=AUTH, params=ana).status_code == 404
    lib = client.get("/v1/library", headers=AUTH, params=ana).json()
    assert {f["name"] for f in lib["folders"]} == {"Tensor", "Claims"} and lib["unfiled"] == 1
    lib = client.get("/v1/library", headers=AUTH, params=mars).json()
    assert {f["name"]: f["total"] for f in lib["folders"]} == {"Tensor": 1, "Claims": 1, "Private notes": 1}
    assert lib["tags"][0] == {"tag": "patents", "count": 3}
    tensor = next(f for f in lib["folders"] if f["name"] == "Tensor")
    assert tensor["color"] == "graphite" and tensor["month_runs"] == 1 and tensor["latest"]["id"] == rid
    assert lib["month"]["runs"] == 3 and lib["month"]["cost"] > 0 and "teal" in lib["colors"]

    # lists: by folder (with sub-folders), tag, search
    ids = lambda **p: [r["id"] for r in client.get("/v1/runs", headers=AUTH, params={**mars, **p}).json()["runs"]]
    assert ids(folder=top) == [rid]
    assert set(ids()) == {rid, unfiled, private_run}
    assert ids(folder="unfiled") == [unfiled]
    assert set(ids(tag="patents", q="patent")) == {rid, unfiled, private_run}
    assert ids(q="no such words") == []

    # nobody hides a colleague's record in their private folder
    r = client.patch("/v1/runs", headers=AUTH, params=mars, json={"ids": [unfiled], "folder_id": mine})
    assert r.status_code == 403
    client.patch("/v1/runs", headers=AUTH, params=ana, json={"ids": [unfiled], "add_tags": ["q3"]})

    # move several, tag, archive and restore
    r = client.patch("/v1/runs", headers=AUTH, params=ana, json={"ids": [rid], "folder_id": None})
    assert r.status_code == 403  # Ana cannot take records out of Mars's confidential folder
    r = client.patch("/v1/runs", headers=AUTH, params=mars,
                     json={"ids": [rid, private_run], "folder_id": mine, "add_tags": ["q3"], "remove_tags": ["patents"]})
    assert r.json() == {"updated": 2}
    assert set(ids(folder=mine)) == {rid, private_run}
    assert client.get(f"/v1/runs/{rid}", headers=AUTH, params=mars).json()["tags"] == ["q3"]
    assert client.get(f"/v1/runs/{unfiled}", headers=AUTH, params=mars).json()["tags"] == ["patents", "q3"]
    client.patch("/v1/runs", headers=AUTH, params=mars, json={"ids": [unfiled], "archived": True})
    assert ids(folder="unfiled") == [] and ids(folder="archive") == [unfiled]
    client.patch("/v1/runs", headers=AUTH, params=mars, json={"ids": [unfiled], "archived": False})
    assert ids(folder="unfiled") == [unfiled]
    client.patch("/v1/runs", headers=AUTH, params=mars, json={"ids": [rid], "folder_id": zr})

    # archiving a folder hides it and what is inside; nothing is deleted
    assert client.patch(f"/v1/folders/{top}", headers=AUTH, params=ana, json={"archived": True}).status_code == 403
    client.patch(f"/v1/folders/{top}", headers=AUTH, params=mars, json={"archived": True})
    assert rid not in ids() and rid in ids(folder="archive")
    assert convene(client, "web:mars", zr)[0] == 400
    client.patch(f"/v1/folders/{top}", headers=AUTH, params=mars, json={"archived": False})
    assert rid in ids()

    # settings: only the owner; a folder cannot move inside itself; rules for a folder
    assert client.patch(f"/v1/folders/{top}", headers=AUTH, params=mars, json={"parent_id": zr}).status_code == 400
    client.patch(f"/v1/folders/{top}", headers=AUTH, params=mars, json={"seats": ["Market"]})
    assert client.get(f"/v1/folders/{zr}/rules", headers=AUTH, params=mars).json()["seats"] == []
    assert convene(client, "web:mars", zr)[0] == 400

    # saved briefs belong to their author
    d = client.post("/v1/drafts", headers=AUTH, params=mars, json={"brief": "Draft one", "folder_id": mine}).json()["id"]
    assert [x["id"] for x in client.get("/v1/drafts", headers=AUTH, params={**mars, "folder": mine}).json()["drafts"]] == [d]
    assert client.get("/v1/drafts", headers=AUTH, params=ana).json()["drafts"] == []
    assert client.delete(f"/v1/drafts/{d}", headers=AUTH, params=ana).status_code == 404
    assert client.delete(f"/v1/drafts/{d}", headers=AUTH, params=mars).status_code == 200
