"""Tests for the council service, with a fake gateway and an in-memory record store."""

import json
import os
import textwrap

import httpx
import pytest
from fastapi.testclient import TestClient

from council import app as council_app

KEY = "test-council-key"


@pytest.fixture()
def config_file(tmp_path):
    p = tmp_path / "council.yaml"
    p.write_text(textwrap.dedent("""
        seats:
          - {model: seat-a, role: Architecture, prompt: Review the design.}
          - {model: seat-b, role: Red team, prompt: Assume it fails.}
          - {model: seat-c, role: Market, prompt: Who buys it.}
        clerk:
          model: clerk-model
          prompt: Sum up.
        scenarios:
          answer: {prompt: Answer alone.}
          draft: {prompt: Write a draft.}
          check: {prompt: Check the draft.}
          cross: {prompt: Challenge one claim.}
        limits: {seatMaxTokens: 300, clerkMaxTokens: 400, retryMaxTokens: 800, timeoutSeconds: 5, maxBriefChars: 1000, concurrentRuns: 1}
    """))
    return str(p)


class MemoryRecords:
    def __init__(self, fail=False):
        self.runs = {}
        self.fail = fail

    async def ensure_schema(self):
        pass

    async def ping(self):
        pass

    async def save(self, run):
        if self.fail:
            raise RuntimeError("database down")
        self.runs[run["id"]] = run

    async def list(self, limit):
        return [{"id": k} for k in list(self.runs)[:limit]]

    async def get(self, run_id):
        return self.runs.get(run_id)

    async def mark_placed(self, run_id):
        self.runs[run_id]["placed"] = True

    async def unplaced(self, limit=100):
        return []

    async def mark_reported(self, run_ids):
        for i in run_ids:
            self.runs[i]["reported"] = True

    async def unreported(self, limit=200):
        return []

    async def select(self, ids, q, limit, offset):
        return [{"id": i} for i in ids if i in self.runs][offset:offset + limit], False


def gateway(fail_models=(), think_models=(), junk_structure_once=False, no_response_format=False):
    calls = []
    junk = {"left": 1 if junk_structure_once else 0}

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer gw-key"
        body = json.loads(request.content)
        calls.append(body)
        if body["model"] in fail_models:
            return httpx.Response(403, json={"error": {"message": "model not allowed"}})
        if body["model"] in think_models and body["max_tokens"] < 500:
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": None,
                                  "reasoning_content": "thinking..."}, "finish_reason": "length"}],
                                  "usage": {"completion_tokens": body["max_tokens"]}},
                                  headers={"x-litellm-response-cost": "0.002"})
        if no_response_format and "response_format" in body:
            return httpx.Response(400, json={"error": {"message": "response_format not supported"}})
        text = f"answer from {body['model']}"
        if body["messages"][0]["content"].startswith("You turn a council") and junk["left"]:
            junk["left"] -= 1
            text = "Here is the record: verdict is to use Git."
        elif body["messages"][0]["content"].startswith("You turn a council"):
            text = json.dumps({"verdict": "Use Git for docs.",
                               "seats": [{"role": "Architecture", "stance": "Git", "lean": "agree", "point": "p"},
                                         {"role": "Red team", "stance": "Wiki", "lean": "disagree", "point": "q"},
                                         {"role": "Nobody", "stance": "x", "lean": "agree", "point": "r"}],
                               "claims": [{"text": "Git is better", "marks": {"Architecture": "agree", "Red team": "bogus"}}],
                               "steps": [{"title": "Move docs", "risk": "people stop writing"}],
                               "open_questions": ["Who owns the docs?"],
                               "points": [{"text": "Move docs to Git", "backers": ["Architecture", "Nobody"],
                                           "scores": {"evidence": 9, "feasibility": "4", "cost": None},
                                           "challenge": {"by": "Red team", "text": "people stop writing"}},
                                          {"text": "Keep the wiki read-only", "backers": [], "scores": {}}]})
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
                              headers={"x-litellm-response-cost": "0.001"})
    return httpx.MockTransport(handler), calls


def make_client(config_file, monkeypatch, records=None, fail_models=(), think_models=(), library=None, catalog=None, **gw):
    monkeypatch.setenv("COUNCIL_CONFIG", config_file)
    monkeypatch.setenv("COUNCIL_API_KEY", KEY)
    monkeypatch.setenv("GATEWAY_KEY", "gw-key")
    monkeypatch.setenv("GATEWAY_URL", "http://gateway")
    monkeypatch.setattr(council_app, "CONFIG_PATH", config_file)
    transport, calls = gateway(fail_models, think_models, **gw)
    settings = council_app.Settings.__new__(council_app.Settings)
    settings.api_key, settings.gateway_url, settings.gateway_key, settings.database_url = KEY, "http://gateway", "gw-key", ""
    settings.config = council_app.load_config(config_file)
    settings.library_url, settings.library_key = "http://library", ("lib-key" if library else "")
    settings.catalog_url, settings.catalog_key = "http://catalog", ("cat-key" if catalog else "")
    if library or catalog:  # fake library and catalog services next to the fake gateway
        gw_transport = transport

        def both(request):
            if request.url.host == "library":
                return library(request)
            if request.url.host == "catalog":
                return catalog(request)
            return gw_transport.handle_request(request)
        transport = httpx.MockTransport(both)
    records = records or MemoryRecords()
    app = council_app.create_app(settings=settings, records=records, transport=transport)
    return TestClient(app), records, calls


AUTH = {"Authorization": f"Bearer {KEY}"}
BRIEF = {"model": "council", "messages": [{"role": "user", "content": "Should we use Git for docs?"}]}


def test_key_required(config_file, monkeypatch):
    client, _, _ = make_client(config_file, monkeypatch)
    with client:
        assert client.post("/v1/chat/completions", json=BRIEF).status_code == 401
        assert client.post("/v1/chat/completions", json=BRIEF, headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/v1/runs", headers={"Authorization": "Bearer wrong"}).status_code == 401
        assert client.get("/healthz").status_code == 200


def test_models(config_file, monkeypatch):
    client, _, _ = make_client(config_file, monkeypatch)
    with client:
        ids = [m["id"] for m in client.get("/v1/models", headers=AUTH).json()["data"]]
        assert ids == ["council", "clerk"]


def test_council_run_non_streaming(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch)
    with client:
        r = client.post("/v1/chat/completions", json={**BRIEF, "user": "u1"}, headers=AUTH)
    assert r.status_code == 200
    d = r.json()
    text = d["choices"][0]["message"]["content"]
    for role in ("Architecture", "Red team", "Market"):
        assert f"### {role}" in text
    assert "## The clerk's summary" in text and "answer from clerk-model" in text
    run = d["council_run"]
    assert run["status"] == "complete" and run["stored"] is True
    assert abs(run["cost_usd"] - 0.005) < 1e-9  # 3 seats, the clerk, and the record's structure
    saved = records.runs[run["id"]]
    assert saved["user"] == "u1" and len(saved["seats"]) == 3 and saved["clerk"]["ok"]
    # each seat got its role in the system message and the brief; caps applied
    seat_calls = [c for c in calls if c["model"].startswith("seat-")]
    assert len(seat_calls) == 3 and all(c["max_tokens"] == 300 for c in seat_calls)
    assert any("Red team" in c["messages"][0]["content"] for c in seat_calls)
    assert all(c["messages"][-1]["content"] == "Should we use Git for docs?" for c in seat_calls)
    clerk_call = [c for c in calls if c["model"] == "clerk-model"][0]
    assert "answer from seat-b" in clerk_call["messages"][1]["content"]


def test_council_run_streaming(config_file, monkeypatch):
    client, records, _ = make_client(config_file, monkeypatch)
    with client:
        with client.stream("POST", "/v1/chat/completions", json={**BRIEF, "stream": True}, headers=AUTH) as r:
            assert r.status_code == 200
            lines = [ln for ln in r.iter_lines() if ln.startswith("data: ")]
    assert lines[-1] == "data: [DONE]"
    text = "".join(json.loads(ln[6:])["choices"][0]["delta"].get("content", "") for ln in lines[:-1])
    assert "Council in session" in text and "### Market" in text and "Decision record" in text
    assert len(records.runs) == 1


def test_a_failed_seat_does_not_stop_the_council(config_file, monkeypatch):
    client, records, _ = make_client(config_file, monkeypatch, fail_models=("seat-b",))
    with client:
        d = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()
    text = d["choices"][0]["message"]["content"]
    assert "No answer: HTTP 403" in text and "2 of 3 seats answered" in text
    assert d["council_run"]["status"] == "partial"


def test_record_failure_is_reported(config_file, monkeypatch):
    client, _, _ = make_client(config_file, monkeypatch, records=MemoryRecords(fail=True))
    with client:
        d = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()
    assert d["council_run"]["stored"] is False
    assert "NOT stored" in d["choices"][0]["message"]["content"]


def test_clerk_passthrough_for_titles(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch)
    with client:
        d = client.post("/v1/chat/completions", headers=AUTH,
                        json={"model": "clerk", "messages": [{"role": "user", "content": "title?"}]}).json()
    assert d["choices"][0]["message"]["content"] == "answer from clerk-model"
    assert len(calls) == 1 and not records.runs


def test_limits(config_file, monkeypatch):
    client, _, _ = make_client(config_file, monkeypatch)
    with client:
        too_long = {"model": "council", "messages": [{"role": "user", "content": "x" * 2000}]}
        assert client.post("/v1/chat/completions", json=too_long, headers=AUTH).status_code == 413
        assert client.post("/v1/chat/completions", json={"model": "gpt-4o", "messages": BRIEF["messages"]},
                           headers=AUTH).status_code == 404
        assert client.post("/v1/chat/completions", json={"model": "council", "messages": []},
                           headers=AUTH).status_code == 400


def test_runs_lookup(config_file, monkeypatch):
    client, _, _ = make_client(config_file, monkeypatch)
    with client:
        run_id = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()["council_run"]["id"]
        assert client.get(f"/v1/runs/{run_id}", headers=AUTH).json()["status"] == "complete"
        assert client.get("/v1/runs/not-a-uuid", headers=AUTH).status_code == 404


def test_a_thinking_model_that_runs_out_of_room_is_asked_again(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, think_models=("seat-c", "clerk-model"))
    with client:
        d = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()
    assert d["council_run"]["status"] == "complete"
    run = records.runs[d["council_run"]["id"]]
    market = [x for x in run["seats"] if x["role"] == "Market"][0]
    assert market["ok"] and market["retried"] and abs(market["cost_usd"] - 0.003) < 1e-9
    assert run["clerk"]["ok"] and run["clerk"]["retried"]
    assert [c["max_tokens"] for c in calls if c["model"] == "seat-c"] == [300, 600]


def test_a_thinking_model_that_never_answers_says_why(config_file, monkeypatch):
    import yaml
    cfg = yaml.safe_load(open(config_file))
    cfg["limits"]["retryMaxTokens"] = 300  # no more room to retry with
    open(config_file, "w").write(yaml.safe_dump(cfg))
    client, _, _ = make_client(config_file, monkeypatch, think_models=("seat-c",))
    with client:
        d = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()
    assert "ran out of room while thinking" in d["choices"][0]["message"]["content"]
    assert d["council_run"]["status"] == "partial"


def test_record_structure_is_checked_and_stored(config_file, monkeypatch):
    client, records, _ = make_client(config_file, monkeypatch)
    with client:
        run_id = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()["council_run"]["id"]
    st = records.runs[run_id]["clerk"]["structure"]
    assert st["verdict"] == "Use Git for docs."
    assert [x["role"] for x in st["seats"]] == ["Architecture", "Red team"]  # unknown roles dropped
    assert st["claims"][0]["marks"] == {"Architecture": "agree", "Red team": "silent", "Market": "silent"}
    assert st["steps"][0]["risk"] == "people stop writing" and st["open_questions"] == ["Who owns the docs?"]
    assert records.runs[run_id]["seats"][0]["color"] is None or isinstance(records.runs[run_id]["seats"][0]["color"], str)


def test_parse_structure_rejects_junk():
    assert council_app.parse_structure("no json here", ["A"]) is None
    assert council_app.parse_structure('{"verdict": ""}', ["A"]) is None
    assert council_app.parse_structure('text before {"verdict": "Yes."} after', ["A"])["verdict"] == "Yes."


def test_event_stream_for_the_front_end(config_file, monkeypatch):
    client, records, _ = make_client(config_file, monkeypatch)
    with client:
        with client.stream("POST", "/v1/runs", json={**BRIEF, "user": "web:raj"}, headers=AUTH) as r:
            assert r.status_code == 200
            body = "".join(r.iter_text())
        assert client.post("/v1/runs", json=BRIEF).status_code == 401
    events = [b.split("\n")[0][7:] for b in body.split("\n\n") if b.startswith("event: ")]
    assert events[0] == "start" and events.count("seat") == 3
    assert events[-3:] == ["clerk", "structure", "done"]
    run = list(records.runs.values())[0]
    assert run["user"] == "web:raj"


def test_parse_structure_skips_thinking_and_stray_braces():
    text = '<think>maybe {"verdict": "No."}</think>Note {not json}. ```json\n{"Verdict": "Yes.", "steps": []}\n```'
    assert council_app.parse_structure(text, ["A"])["verdict"] == "Yes."
    assert council_app.structure_from('{"answer": 1}', ["A"]) == (None, "a JSON object without a verdict")


def test_structure_is_asked_again_when_unreadable(config_file, monkeypatch, caplog):
    client, records, calls = make_client(config_file, monkeypatch, junk_structure_once=True)
    with client:
        run_id = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()["council_run"]["id"]
    assert records.runs[run_id]["clerk"]["structure"]["verdict"] == "Use Git for docs."
    st_calls = [c for c in calls if c["messages"][0]["content"].startswith("You turn a council")]
    assert len(st_calls) == 2 and st_calls[0]["response_format"] == {"type": "json_object"}
    assert "no JSON object" in caplog.text and "Should we use Git" not in caplog.text


def test_structure_without_response_format_support(config_file, monkeypatch):
    client, records, _ = make_client(config_file, monkeypatch, no_response_format=True)
    with client:
        run_id = client.post("/v1/chat/completions", json=BRIEF, headers=AUTH).json()["council_run"]["id"]
    assert records.runs[run_id]["clerk"]["structure"]["verdict"] == "Use Git for docs."


def test_a_folder_s_rules_from_the_library_decide_the_seats(config_file, monkeypatch):
    seen = {"placed": []}

    def library(request):
        assert request.headers["authorization"] == "Bearer lib-key"
        if request.url.path.endswith("/rules"):
            assert request.url.params["user"] == "web:mars"
            if "aaaaaaaa" in request.url.path:
                return httpx.Response(403, json={"detail": "you cannot convene the council in that folder"})
            return httpx.Response(200, json={"folder_id": "11111111-1111-4111-8111-111111111111", "path": "Tensor",
                                             "roles": ["Architecture", "Red team"], "zero_retention": False, "confidential": False})
        if request.url.path == "/v1/placements":
            seen["placed"] += json.loads(request.content)
            return httpx.Response(200, json={"placed": 1})
        return httpx.Response(404)

    client, records, calls = make_client(config_file, monkeypatch, library=library)
    folder = "11111111-1111-4111-8111-111111111111"
    with client:
        r = client.post("/v1/runs", headers=AUTH, json={"messages": BRIEF["messages"], "user": "web:mars", "folder_id": folder,
                                                        "tags": ["q1"]})
        assert r.status_code == 200
        refused = client.post("/v1/runs", headers=AUTH, json={"messages": BRIEF["messages"], "user": "web:mars",
                                                              "folder_id": "aaaaaaaa-1111-4111-8111-111111111111"})
        assert refused.status_code == 403 and "cannot convene" in refused.json()["detail"]
        seats = client.get("/v1/seats", headers=AUTH).json()
    models = {c["model"] for c in calls if c["model"].startswith("seat-")}
    assert {"seat-a", "seat-b"} <= models and "seat-c" not in models
    run = next(iter(records.runs.values()))
    assert run["rules"]["seats"] == ["Architecture", "Red team"] and run["rules"]["path"] == "Tensor"
    assert run["placed"] is True
    assert seen["placed"][0]["folder_id"] == folder and seen["placed"][0]["tags"] == ["q1"] and seen["placed"][0]["owner"] == "web:mars"
    assert [x["role"] for x in seats["seats"]] == ["Architecture", "Red team", "Market"]


def test_without_a_library_runs_go_on_and_folders_are_refused(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch)
    with client:
        ok = client.post("/v1/runs", headers=AUTH, json={"messages": BRIEF["messages"], "user": "u"})
        assert ok.status_code == 200
        no = client.post("/v1/runs", headers=AUTH, json={"messages": BRIEF["messages"], "user": "u",
                                                         "folder_id": "11111111-1111-4111-8111-111111111111"})
        assert no.status_code == 503
    assert all(r.get("placed") is None for r in records.runs.values())


def test_apply_constraints():
    seats = [{"role": "A", "keeps": "nothing"}, {"role": "B", "keeps": "55 days"}, {"role": "C", "keeps": "nothing"}]
    assert council_app.apply_constraints(seats, {"roles": None, "zero_retention": False})["seats"] == ["A", "B", "C"]
    r = council_app.apply_constraints(seats, {"roles": ["A", "B"], "zero_retention": True})
    assert r["seats"] == ["A"] and r["limited"]


def test_catalog_budget_and_reports(config_file, monkeypatch):
    seen = {"estimates": [], "reports": []}
    left = {"usd": 50.0}

    def catalog(request):
        assert request.headers["authorization"] == "Bearer cat-key"
        body = json.loads(request.content)
        if request.url.path == "/v1/estimate":
            seen["estimates"].append(body)
            about = 0.05
            return httpx.Response(200, json={"about_usd": about, "max_usd": 0.2, "fits": about <= left["usd"],
                                             "budget": {"left_usd": left["usd"], "limit_usd": 100}})
        if request.url.path == "/v1/runs":
            seen["reports"].append(body)
            return httpx.Response(200, json={"reported": len(body)})
        return httpx.Response(404)

    client, records, _ = make_client(config_file, monkeypatch, catalog=catalog)
    with client:
        r = client.post("/v1/chat/completions", headers=AUTH, json=BRIEF)
        assert r.status_code == 200
        e = seen["estimates"][-1]
        assert e["brief_chars"] == len("Should we use Git for docs?") and e["clerk"]["model"]
        assert len(e["seats"]) == len(client.get("/v1/seats", headers=AUTH).json()["seats"])
        report = seen["reports"][-1][0]
        assert report["cost_usd"] >= 0 and {a["kind"] for a in report["answers"]} == {"seat", "clerk"}
        assert not any("text" in a for a in report["answers"])  # counts and times only
        assert records.runs[report["run_id"]]["reported"] is True
        assert client.get("/v1/seats", headers=AUTH).json()["limits"]["seat_max_tokens"] > 0
        left["usd"] = 0.01
        r = client.post("/v1/chat/completions", headers=AUTH, json=BRIEF)
        assert r.status_code == 402 and "budget" in r.json()["detail"]
        # an estimate before convening: Unfiled, every seat
        n = len(seen["estimates"])
        r = client.post("/v1/estimate", headers=AUTH, json={"brief_chars": 800, "user": "web:mars"})
        assert r.status_code == 200 and r.json()["about_usd"] == 0.05
        assert seen["estimates"][n]["brief_chars"] == 800 and seen["estimates"][n]["zero_retention"] is False
        assert client.post("/v1/estimate", headers=AUTH, json={"folder_id": "x"}).status_code == 404


def test_catalog_down_does_not_stop_a_run(config_file, monkeypatch):
    def catalog(request):
        raise httpx.ConnectError("down")
    client, records, _ = make_client(config_file, monkeypatch, catalog=catalog)
    with client:
        assert client.post("/v1/chat/completions", headers=AUTH, json=BRIEF).status_code == 200
        assert not any(r.get("reported") for r in records.runs.values())


def picked_catalog(seen, known=("seat-a", "seat-b", "seat-c", "other-model", "clerk-model", "cheap-clerk"),
                   keeps_data=("other-model",), left=50.0, down=False):
    """A fake catalog: knows some models, some of whose providers keep data."""
    def catalog(request):
        if down:
            raise httpx.ConnectError("down")
        body = json.loads(request.content)
        if request.url.path == "/v1/runs":
            return httpx.Response(200, json={"reported": len(body)})
        seen.append(body)
        names = [x["model"] for x in body["seats"]] + [body["clerk"]["model"]]
        if any(n not in known for n in names):
            return httpx.Response(400, json={"detail": "unknown model: x"})
        zero = body.get("zero_retention")
        seats = [{"role": x["role"], "model": x["model"], "keeps": "55 days" if x["model"] in keeps_data else "nothing",
                  "allowed": not (zero and x["model"] in keeps_data), "about_usd": 0.001, "max_usd": 0.01, "seconds": 9}
                 for x in body["seats"]]
        return httpx.Response(200, json={"seats": seats, "clerk": {"model": body["clerk"]["model"], "allowed": True},
                                         "about_usd": 0.01, "max_usd": 0.05, "seconds": 20, "fits": 0.01 <= left,
                                         "warn": False, "allowed": all(s["allowed"] for s in seats),
                                         "budget": {"left_usd": left, "limit_usd": 100}})
    return catalog


def zero_library(request):
    if request.url.path.endswith("/rules"):
        return httpx.Response(200, json={"folder_id": "11111111-1111-4111-8111-111111111111", "path": "Tensor",
                                         "roles": ["Architecture", "Red team"], "zero_retention": True, "confidential": False})
    return httpx.Response(200, json={"placed": 1})


def test_picked_seats_and_models(config_file, monkeypatch):
    seen = []
    client, records, calls = make_client(config_file, monkeypatch, catalog=picked_catalog(seen))
    pick = {"messages": BRIEF["messages"], "user": "web:mars",
            "seats": [{"role": "Market", "model": "other-model"}, {"role": "Architecture", "model": "seat-a"}],
            "clerk": {"model": "cheap-clerk"}}
    with client:
        with client.stream("POST", "/v1/runs", json=pick, headers=AUTH) as r:
            assert r.status_code == 200
            body = "".join(r.iter_text())
        start = json.loads(body.split("event: start\ndata: ", 1)[1].split("\n", 1)[0])
        assert [(s["role"], s["model"], s["keeps"]) for s in start["seats"]] == [("Market", "other-model", "55 days"),
                                                                                  ("Architecture", "seat-a", "nothing")]
        used = {c["model"] for c in calls}
        assert {"other-model", "seat-a", "cheap-clerk"} <= used and "seat-b" not in used and "clerk-model" not in used
        run = next(iter(records.runs.values()))
        assert run["rules"]["models"] == {"Market": "other-model", "Architecture": "seat-a"}
        assert run["rules"]["clerk_model"] == "cheap-clerk" and run["rules"]["chosen"] is True
        assert run["clerk"]["model"] == "cheap-clerk"
        # refusals: an unknown model, a seat twice, no such seat
        bad = lambda **k: client.post("/v1/runs", headers=AUTH, json={**pick, **k}).status_code
        assert bad(seats=[{"role": "Market", "model": "nope"}]) == 400
        assert bad(seats=[{"role": "Market", "model": "seat-a"}, {"role": "Market", "model": "seat-b"}]) == 400
        assert bad(seats=[{"role": "Nobody", "model": "seat-a"}]) == 400
        assert bad(seats=[]) == 400


def test_picked_models_in_a_zero_retention_folder(config_file, monkeypatch):
    seen = []
    client, records, calls = make_client(config_file, monkeypatch, library=zero_library, catalog=picked_catalog(seen))
    folder = "11111111-1111-4111-8111-111111111111"
    with client:
        post = lambda seats: client.post("/v1/runs", headers=AUTH, json={"messages": BRIEF["messages"], "user": "web:mars",
                                                                      "folder_id": folder, "seats": seats})
        r = post([{"role": "Market", "model": "seat-a"}])           # a role the folder leaves out
        assert r.status_code == 403 and "Market" in r.json()["detail"]
        r = post([{"role": "Architecture", "model": "other-model"}])  # its provider keeps data
        assert r.status_code == 403 and "zero-retention" in r.json()["detail"]
        assert seen[-1]["zero_retention"] is True
        assert post([{"role": "Red team", "model": "seat-c"}]).status_code == 200
        # the estimate says why instead of refusing
        e = client.post("/v1/estimate", headers=AUTH, json={"brief_chars": 300, "user": "web:mars", "folder_id": folder,
                                                             "seats": [{"role": "Architecture", "model": "other-model"}]}).json()
        assert e["allowed"] is False and e["folder"] == {"path": "Tensor", "roles": ["Architecture", "Red team"],
                                                         "zero_retention": True}


def test_picked_models_need_the_catalog(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, catalog=picked_catalog([], down=True))
    with client:
        post = lambda seats, clerk=None: client.post("/v1/runs", headers=AUTH, json={
            "messages": BRIEF["messages"], "user": "web:mars", "seats": seats, "clerk": clerk})
        assert post([{"role": "Market", "model": "other-model"}]).status_code == 503
        assert post([{"role": "Market", "model": "seat-c"}], {"model": "cheap-clerk"}).status_code == 503
        assert post([{"role": "Market", "model": "seat-c"}]).status_code == 200  # the configured model, the catalog down


def test_picked_seats_over_budget(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, catalog=picked_catalog([], left=0.001))
    with client:
        r = client.post("/v1/runs", headers=AUTH, json={"messages": BRIEF["messages"], "user": "web:mars",
                                                        "seats": [{"role": "Market", "model": "seat-c"}]})
        assert r.status_code == 402 and "budget" in r.json()["detail"]


def events_of(body):
    out = []
    for block in body.split("\n\n"):
        lines = dict(l.split(": ", 1) for l in block.split("\n") if ": " in l and not l.startswith(":"))
        if "event" in lines:
            out.append((lines["event"], json.loads(lines["data"])))
    return out


def run_scenario(client, scenario, seats=None, user="web:mars"):
    body = {"messages": BRIEF["messages"], "user": user, "scenario": scenario}
    if seats is not None:
        body["seats"] = seats
    with client.stream("POST", "/v1/runs", json=body, headers=AUTH) as r:
        assert r.status_code == 200, r.read()
        return events_of("".join(r.iter_text()))


def test_scenario_one_model(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, catalog=picked_catalog([]))
    with client:
        ev = run_scenario(client, "one", [{"role": "Answers", "model": "seat-b"}])
    start = ev[0][1]
    assert start["scenario"] == "one" and [s["role"] for s in start["seats"]] == ["Answers"]
    seat_calls = [c for c in calls if c["model"] == "seat-b"]
    assert len(seat_calls) == 1 and seat_calls[0]["messages"][0]["content"].startswith("Answer alone.")
    run = next(iter(records.runs.values()))
    assert run["scenario"] == "one" and run["rules"]["scenario"] == "one" and run["rules"]["estimate"]["about_usd"] == 0.01


def test_scenario_draft_and_check(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, catalog=picked_catalog([]))
    with client:
        ev = run_scenario(client, "draft", [{"role": "Checks", "model": "seat-c"}, {"role": "Drafts", "model": "seat-a"}])
        assert client.post("/v1/runs", headers=AUTH, json={**BRIEF, "user": "x", "scenario": "draft",
                                                           "seats": [{"role": "Drafts", "model": "seat-a"}]}).status_code == 400
    seats = [v for k, v in ev if k == "seat"]
    assert [s["role"] for s in seats] == ["Drafts", "Checks"]               # in turn
    check = next(c for c in calls if c["model"] == "seat-c")
    assert check["messages"][0]["content"].startswith("Check the draft.")
    assert "The draft answer to check:" in check["messages"][-1]["content"] and "answer from seat-a" in check["messages"][-1]["content"]


def test_scenario_full_council_with_round_2(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, catalog=picked_catalog([]))
    pick = [{"role": "Architecture", "model": "seat-a"}, {"role": "Red team", "model": "seat-b"}, {"role": "Market", "model": "seat-c"}]
    with client:
        ev = run_scenario(client, "full", pick)
        # every seat the folder allows
        r = client.post("/v1/runs", headers=AUTH, json={**BRIEF, "user": "x", "scenario": "full", "seats": pick[:2]})
        assert r.status_code == 400 and "Market" in r.json()["detail"]
        assert client.post("/v1/runs", headers=AUTH, json={**BRIEF, "user": "x", "scenario": "panel"}).status_code == 400
    kinds = [k for k, _ in ev]
    assert kinds.count("seat") == 6 and "round" in kinds and kinds.index("round") < len(kinds) - 1
    second = [v for k, v in ev if k == "seat" and v.get("round") == 2]
    assert len(second) == 3
    cross = [c for c in calls if "Now round 2" in c["messages"][-1]["content"]]
    assert len(cross) == 3 and all("Challenge one claim." in c["messages"][0]["content"] for c in cross)
    clerk = next(c for c in calls if c["model"] == "clerk-model" and "Round 2, the cross-examination" in c["messages"][1]["content"])
    assert clerk
    run = next(iter(records.runs.values()))
    assert run["scenario"] == "full" and len(run["rounds"][0]["answers"]) == 3
    pts = run["clerk"]["structure"]["points"]
    assert pts[0] == {"text": "Move docs to Git", "backers": ["Architecture"], "scores": {"evidence": 5, "feasibility": 4, "cost": 3},
                      "challenge": {"by": "Red team", "text": "people stop writing"}}
    assert pts[1]["scores"] == {"evidence": 3, "feasibility": 3, "cost": 3} and pts[1]["challenge"] == {"by": "", "text": ""}


class CallRecords(MemoryRecords):
    async def get(self, run_id):
        r = self.runs.get(run_id)
        return {**r, "calls": r.get("calls", {}), "final": r.get("final")} if r else None

    async def set_call(self, run_id, n, call):
        calls = self.runs[run_id].setdefault("calls", {})
        if call is None:
            calls.pop(str(n), None)
        else:
            calls[str(n)] = call
        return calls

    async def set_final(self, run_id, final):
        self.runs[run_id]["final"] = final


def test_calls_and_the_final_decision(config_file, monkeypatch):
    client, records, calls = make_client(config_file, monkeypatch, records=CallRecords(), catalog=picked_catalog([]))
    with client:
        run_scenario(client, "focused", [{"role": "Architecture", "model": "seat-a"}])
        rid = next(iter(records.runs))
        put = lambda n, body, user="web:mars": client.put(f"/v1/runs/{rid}/calls/{n}", headers=AUTH, json={**body, "user": user})
        assert put(0, {"state": "accepted"}, "web:ana").status_code == 403      # only the person who convened it
        assert put(5, {"state": "accepted"}).status_code == 404
        assert put(0, {"state": "maybe"}).status_code == 400
        assert put(0, {"state": "edited"}).status_code == 400                     # wording needed
        final = lambda: client.post(f"/v1/runs/{rid}/final", headers=AUTH, json={"user": "web:mars"})
        assert put(0, {"state": "edited", "wording": "Move the docs to Git within a month"}).json()["calls"]["0"]["state"] == "edited"
        r = final()
        assert r.status_code == 409 and "open: 2" in r.json()["detail"]
        assert put(1, {"state": "rejected"}).status_code == 200
        f = final().json()
        assert f["kept"] == ["Move the docs to Git within a month"] and f["rejected"] == ["Keep the wiki read-only"]
        assert "Not adopted:" in f["text"] and records.runs[rid]["final"]["by"] == "web:mars"
        assert put(1, {"state": "open"}).json()["calls"] == {"0": records.runs[rid]["calls"]["0"]}
