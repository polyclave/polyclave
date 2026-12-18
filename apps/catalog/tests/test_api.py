"""The catalog API against PostgreSQL, with a fake gateway. Set CATALOG_TEST_DATABASE_URL to an empty
database you can throw away (CI starts one); skipped otherwise."""

import os
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

from catalog import app as catalog_app

DB = os.environ.get("CATALOG_TEST_DATABASE_URL")
KEY = "test-catalog-key"
AUTH = {"Authorization": f"Bearer {KEY}"}
pytestmark = pytest.mark.skipif(not DB, reason="set CATALOG_TEST_DATABASE_URL to run the database tests")

GATEWAY = {"data": [
    {"model_name": "claude-opus-5.5", "litellm_params": {"model": "openai/x", "input_cost_per_token": 4e-06,
                                                         "output_cost_per_token": 2e-05},
     "model_info": {"seat": "1", "maker": "Anthropic", "data_terms": "zero-retention"}},
    {"model_name": "gemini-4-carbon", "litellm_params": {},
     "model_info": {"seat": "3", "maker": "Google", "data_terms": "logged-55-days", "input_cost_per_token": 5e-06,
                    "output_cost_per_token": 3e-05}},
    {"model_name": "clerk", "litellm_params": {"input_cost_per_token": 1.32e-06, "output_cost_per_token": 3.96e-06},
     "model_info": {"seat": "clerk", "maker": "DeepSeek", "data_terms": "zero-retention"}},
]}


def gateway(models):
    def handle(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/model/info" and req.headers["authorization"] == "Bearer gw-key"
        return httpx.Response(200, json=models["now"])
    return httpx.MockTransport(handle)


@pytest.fixture()
def client():
    import psycopg
    with psycopg.connect(DB, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS answers, runs, models CASCADE")
    s = catalog_app.Settings.__new__(catalog_app.Settings)
    s.api_key, s.database_url, s.gateway_url, s.gateway_key, s.budget_usd = KEY, DB, "http://gw:4000", "gw-key", 1.0
    models = {"now": GATEWAY}
    with TestClient(catalog_app.create_app(settings=s, transport=gateway(models), refresh=False)) as c:
        c.models = models
        yield c


def run(cost, answers, at=None):
    return {"run_id": str(uuid.uuid4()), "user": "web:mars", "cost_usd": cost,
            "at": (at or datetime.now(timezone.utc)).isoformat(), "answers": answers,
            "brief": "never stored"}


def test_key_required(client):
    assert client.get("/v1/models").status_code == 401
    assert client.get("/healthz").status_code == 200


def test_catalog_end_to_end(client):
    assert client.post("/v1/models/refresh", headers=AUTH).json() == {"models": 3}
    ms = {m["name"]: m for m in client.get("/v1/models", headers=AUTH).json()["models"]}
    assert ms["claude-opus-5.5"]["usd_in"] == 4.0 and ms["claude-opus-5.5"]["usd_out"] == 20.0
    assert ms["gemini-4-carbon"]["keeps"] == "55 days" and not ms["gemini-4-carbon"]["keeps_nothing"]
    assert ms["claude-opus-5.5"]["typical"]["answers"] == 0
    assert list(ms)[-1] == "clerk"

    # the council reports runs; typical answers and the month's spend follow
    r1 = run(0.40, [{"model": "claude-opus-5.5", "kind": "seat", "role": "Architecture", "input_tokens": 900,
                     "output_tokens": 800, "seconds": 11.2, "ok": True, "text": "dropped"},
                    {"model": "clerk", "kind": "clerk", "input_tokens": 3000, "output_tokens": 600, "seconds": 6, "ok": True}])
    assert client.post("/v1/runs", headers=AUTH, json=r1).json() == {"reported": 1}
    assert client.post("/v1/runs", headers=AUTH, json=[r1]).json() == {"reported": 0}  # once only
    old = run(5.0, [], datetime.now(timezone.utc) - timedelta(days=40))
    client.post("/v1/runs", headers=AUTH, json=old)
    b = client.get("/v1/budget", headers=AUTH).json()
    assert b["spent_usd"] == 0.4 and b["left_usd"] == 0.6 and b["limit_usd"] == 1.0 and "you_usd" not in b
    assert client.get("/v1/budget?user=web:mars", headers=AUTH).json()["you_usd"] == 0.4
    assert client.get("/v1/budget?user=web:other", headers=AUTH).json()["you_usd"] == 0.0
    priced = {m["name"]: m for m in client.get("/v1/models?brief_chars=400", headers=AUTH).json()["models"]}
    assert priced["claude-opus-5.5"]["this_brief_usd"] == round((450 * 4 + 800 * 20) / 1e6, 6)
    ms = {m["name"]: m for m in client.get("/v1/models", headers=AUTH).json()["models"]}
    assert ms["claude-opus-5.5"]["typical"] == {"output_tokens": 800, "seconds": 11.2, "answers": 1}

    e = client.post("/v1/estimate", headers=AUTH, json={"brief_chars": 400, "seats": [
        {"role": "Architecture", "model": "claude-opus-5.5"}, {"role": "Economics", "model": "gemini-4-carbon"}],
        "clerk": {"model": "clerk"}, "seat_max_tokens": 4000, "clerk_max_tokens": 6000, "zero_retention": True}).json()
    assert e["fits"] and e["budget"]["left_usd"] == 0.6
    assert [s["allowed"] for s in e["seats"]] == [True, False] and not e["allowed"]
    assert client.post("/v1/estimate", headers=AUTH, json={"seats": [{"model": "nope"}]}).status_code == 400

    # a model leaving the gateway is kept but inactive
    client.models["now"] = {"data": GATEWAY["data"][1:]}
    assert client.post("/v1/models/refresh", headers=AUTH).json() == {"models": 2}
    assert "claude-opus-5.5" not in {m["name"] for m in client.get("/v1/models", headers=AUTH).json()["models"]}
    assert "claude-opus-5.5" in {m["name"] for m in client.get("/v1/models?all=true", headers=AUTH).json()["models"]}
