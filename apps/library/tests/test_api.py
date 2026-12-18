"""The library API against PostgreSQL. Set LIBRARY_TEST_DATABASE_URL to an empty database you can
throw away (CI starts one); skipped otherwise."""

import os
import uuid
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from library import app as library_app

DB = os.environ.get("LIBRARY_TEST_DATABASE_URL")
KEY = "test-library-key"
AUTH = {"Authorization": f"Bearer {KEY}"}
pytestmark = pytest.mark.skipif(not DB, reason="set LIBRARY_TEST_DATABASE_URL to run the database tests")


@pytest.fixture()
def client():
    import psycopg
    with psycopg.connect(DB, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS preferences, councils, drafts, placements, folders CASCADE")
    s = library_app.Settings.__new__(library_app.Settings)
    s.api_key, s.database_url = KEY, DB
    with TestClient(library_app.create_app(settings=s)) as c:
        yield c


def place(c, owner, folder=None, tags=(), verdict="v"):
    rid = str(uuid.uuid4())
    r = c.post("/v1/placements", headers=AUTH, json={"run_id": rid, "owner": owner, "folder_id": folder, "tags": list(tags),
                                                     "created_at": datetime.now(timezone.utc).isoformat(), "cost_usd": 0.02,
                                                     "verdict": verdict})
    assert r.json() == {"placed": 1}
    return rid


def test_key_required(client):
    assert client.get("/v1/library").status_code == 401
    assert client.get("/healthz").status_code == 200


def test_library_end_to_end(client):
    mars, ana = {"user": "web:mars"}, {"user": "web:ana"}
    top = client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "Tensor", "visibility": "shared",
                                                                       "color": "graphite"}).json()["id"]
    zr = client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "Claims", "parent_id": top, "visibility": "shared",
                                                                      "zero_retention": True, "confidential": True,
                                                                      "seats": ["Architecture", "Red team"]}).json()["id"]
    mine = client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "Private notes"}).json()["id"]
    assert client.post("/v1/folders", headers=AUTH, params=mars, json={"name": "tensor"}).status_code == 409

    # rules for convening, checked for the person
    r = client.get(f"/v1/folders/{zr}/rules", headers=AUTH, params=mars).json()
    assert r == {"folder_id": zr, "path": "Tensor › Claims", "roles": ["Architecture", "Red team"],
                 "zero_retention": True, "confidential": True}
    assert client.get(f"/v1/folders/{zr}/rules", headers=AUTH, params=ana).status_code == 403
    assert client.get(f"/v1/folders/{mine}/rules", headers=AUTH, params=ana).status_code == 404
    assert client.get("/v1/folders/unfiled/rules", headers=AUTH, params=ana).json()["roles"] is None

    a = place(client, "web:mars", zr, ["patents"], "Hold 102%")
    u = place(client, "web:ana", None, ["patents"])
    p = place(client, "web:mars", mine, ["patents"])
    assert client.post("/v1/placements", headers=AUTH, json={"run_id": a, "folder_id": None}).json() == {"placed": 0}

    lib = client.get("/v1/library", headers=AUTH, params=ana).json()
    assert {f["name"] for f in lib["folders"]} == {"Tensor", "Claims"} and lib["unfiled"] == 1
    lib = client.get("/v1/library", headers=AUTH, params=mars).json()
    t = next(f for f in lib["folders"] if f["name"] == "Tensor")
    assert t["color"] == "graphite" and t["total"] == 1 and t["month_runs"] == 1 and t["latest"]["verdict"] == "Hold 102%"
    assert lib["month"]["runs"] == 3 and lib["tags"][0] == {"tag": "patents", "count": 3}
    assert lib["yours"] == {"records": 2, "folders": 3}
    assert client.get("/v1/library", headers=AUTH, params=ana).json()["yours"] == {"records": 1, "folders": 0}

    sel = lambda **q: client.get("/v1/selection", headers=AUTH, params={**mars, **q}).json()
    assert sel(folder=top) == {"ids": [a]}
    assert set(sel()["ids"]) == {a, u, p}
    assert sel(folder="unfiled")["ids"] == [u]
    assert set(sel(tag="patents")["ids"]) == {a, u, p}
    assert set(client.get("/v1/selection", headers=AUTH, params={**ana}).json()["ids"]) == {a, u}   # never Mars's private record

    # visibility of one record, and a record the library does not know yet
    assert client.get(f"/v1/placements/{p}", headers=AUTH, params=ana).status_code == 404
    assert client.get(f"/v1/placements/{a}", headers=AUTH, params=ana).json()["can_move"] is False
    unknown = str(uuid.uuid4())
    assert client.get(f"/v1/placements/{unknown}", headers=AUTH, params=ana).status_code == 404
    got = client.post("/v1/placements/lookup", headers=AUTH, params=ana, json={"ids": [a, p, u]}).json()["placements"]
    assert set(got) == {a, u} and got[a]["path"] == "Tensor › Claims"

    # move, tag, archive and restore, with the rules
    pat = lambda who, **b: client.patch("/v1/placements", headers=AUTH, params=who, json=b)
    assert pat(ana, ids=[a], folder_id=None).status_code == 403        # out of a confidential folder
    assert pat(mars, ids=[u], folder_id=mine).status_code == 403       # a colleague's record into a private folder
    assert pat(mars, ids=[unknown], add_tags=["x"]).status_code == 404
    assert pat(mars, ids=[a, p], folder_id=mine, add_tags=["q3"], remove_tags=["patents"]).json() == {"updated": 2}
    assert set(sel(folder=mine)["ids"]) == {a, p}
    pat(mars, ids=[u], archived=True)
    assert sel(folder="archive")["ids"] == [u] and u not in sel()["ids"]
    pat(mars, ids=[u], archived=False)
    assert u in sel()["ids"]

    # archiving a folder hides what is inside; nothing is deleted
    assert client.patch(f"/v1/folders/{mine}", headers=AUTH, params=ana, json={"archived": True}).status_code == 404
    client.patch(f"/v1/folders/{mine}", headers=AUTH, params=mars, json={"archived": True})
    assert set(sel(folder="archive")["ids"]) == {a, p}
    assert client.get(f"/v1/folders/{mine}/rules", headers=AUTH, params=mars).status_code == 400
    client.patch(f"/v1/folders/{mine}", headers=AUTH, params=mars, json={"archived": False})
    assert client.patch(f"/v1/folders/{top}", headers=AUTH, params=mars, json={"parent_id": zr}).status_code == 400

    # saved briefs belong to their author
    d = client.post("/v1/drafts", headers=AUTH, params=mars, json={"brief": "Draft one", "folder_id": mine}).json()["id"]
    assert [x["id"] for x in client.get("/v1/drafts", headers=AUTH, params={**mars, "folder": mine}).json()["drafts"]] == [d]
    assert client.get("/v1/drafts", headers=AUTH, params=ana).json()["drafts"] == []
    assert client.delete(f"/v1/drafts/{d}", headers=AUTH, params=ana).status_code == 404
    assert client.delete(f"/v1/drafts/{d}", headers=AUTH, params=mars).status_code == 200


def test_import_from_7_0_keeps_ids_and_runs_once(client):
    top, sub, rid, did = (str(uuid.uuid4()) for _ in range(4))
    body = {"folders": [{"id": sub, "parent_id": top, "name": "Sub", "owner": "web:mars", "visibility": "private", "depth": 1},
                        {"id": top, "parent_id": None, "name": "Top", "owner": "web:mars", "visibility": "shared",
                         "zero_retention": True, "color": "teal", "depth": 0}],
            "drafts": [{"id": did, "owner": "web:mars", "folder_id": sub, "brief": "b", "created_at": "2026-12-01T00:00:00Z",
                        "updated_at": "2026-12-01T00:00:00Z"}],
            "placements": [{"run_id": rid, "owner": "web:mars", "folder_id": sub, "tags": ["t"], "created_at": "2026-12-01T00:00:00Z",
                            "cost_usd": 0.01, "verdict": "v"}]}
    assert client.post("/v1/import", headers=AUTH, json=body).json() == {"folders": 2, "drafts": 1, "placements": 1}
    assert client.post("/v1/import", headers=AUTH, json=body).json() == {"folders": 0, "drafts": 0, "placements": 0}
    lib = client.get("/v1/library", headers=AUTH, params={"user": "web:mars"}).json()
    assert {f["name"]: f["constraints"]["zero_retention"] for f in lib["folders"]} == {"Top": True, "Sub": True}
    assert client.get(f"/v1/placements/{rid}", headers=AUTH, params={"user": "web:ana"}).status_code == 404


def test_saved_councils(client):
    mars, ana = {"user": "web:mars"}, {"user": "web:ana"}
    full = {"name": "Stablecoin review", "scenario": "full", "seats": [{"role": "Architecture", "model": "m1"},
            {"role": "Market", "model": "m2"}], "clerk_model": "clerk", "default": True}
    a = client.post("/v1/councils", headers=AUTH, params=mars, json=full).json()
    assert a["default"] is True and a["seats"][1] == {"role": "Market", "model": "m2"}
    b = client.post("/v1/councils", headers=AUTH, params=mars, json={"name": "  Quick   check ", "scenario": "one",
                                                                      "seats": [{"role": "Answers", "model": "m3"}]}).json()
    assert b["name"] == "Quick check" and b["default"] is False and b["clerk_model"] is None
    assert client.post("/v1/councils", headers=AUTH, params=mars, json={**full, "default": False}).status_code == 409   # same name
    bad = lambda body: client.post("/v1/councils", headers=AUTH, params=mars, json=body).status_code
    assert bad({**full, "name": "x", "scenario": "panel"}) == 400
    assert bad({**full, "name": "y", "seats": []}) == 400
    assert bad({**full, "name": "z", "seats": [{"role": "A", "model": "m"}, {"role": "A", "model": "n"}]}) == 400
    # private to the person; one default at a time
    assert client.get("/v1/councils", headers=AUTH, params=ana).json() == {"councils": []}
    assert client.patch(f"/v1/councils/{b['id']}", headers=AUTH, params=ana, json={"name": "Mine"}).status_code == 404
    assert client.patch(f"/v1/councils/{b['id']}", headers=AUTH, params=mars, json={"default": True}).json()["default"] is True
    got = client.get("/v1/councils", headers=AUTH, params=mars).json()["councils"]
    assert [(c["name"], c["default"]) for c in got] == [("Quick check", True), ("Stablecoin review", False)]
    assert client.patch(f"/v1/councils/{a['id']}", headers=AUTH, params=mars, json={"name": "Reserve review"}).json()["scenario"] == "full"
    assert client.delete(f"/v1/councils/{a['id']}", headers=AUTH, params=ana).status_code == 404
    assert client.delete(f"/v1/councils/{a['id']}", headers=AUTH, params=mars).status_code == 200
    assert [c["name"] for c in client.get("/v1/councils", headers=AUTH, params=mars).json()["councils"]] == ["Quick check"]


def test_preferences(client):
    mars, ana = {"user": "web:mars"}, {"user": "web:ana"}
    assert client.get("/v1/preferences", headers=AUTH, params=mars).json() == {"density": "compact", "theme": "light", "saved": False}
    assert client.put("/v1/preferences", headers=AUTH, params=mars, json={"theme": "dark"}).json() == \
        {"density": "compact", "theme": "dark", "saved": True}
    assert client.put("/v1/preferences", headers=AUTH, params=mars, json={"density": "comfortable"}).json()["theme"] == "dark"
    assert client.get("/v1/preferences", headers=AUTH, params=mars).json() == {"density": "comfortable", "theme": "dark", "saved": True}
    assert client.get("/v1/preferences", headers=AUTH, params=ana).json()["saved"] is False   # one person's look only
    for bad in ({"theme": "blue"}, {"density": "tiny"}, {"font": "big"}, ["dark"]):
        assert client.put("/v1/preferences", headers=AUTH, params=mars, json=bad).status_code == 400
    assert client.get("/v1/preferences", headers=AUTH).status_code in (400, 401, 403)          # no person
    assert client.get("/v1/preferences", params=mars).status_code == 401                         # no key
