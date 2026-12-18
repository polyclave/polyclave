"""The decision records in PostgreSQL. Set COUNCIL_TEST_DATABASE_URL to an empty database you can
throw away (CI starts one); skipped otherwise."""

import asyncio
import os
import uuid

import pytest

from council import app as council_app

DB = os.environ.get("COUNCIL_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB, reason="set COUNCIL_TEST_DATABASE_URL to run the database tests")


def run(rid, brief, verdict):
    return {"id": rid, "user": "web:mars", "status": "complete", "brief": [{"role": "user", "content": brief}],
            "seats": [{"role": "Architecture", "model": "m-a", "ok": True}],
            "clerk": {"ok": True, "text": "t", "structure": {"verdict": verdict, "seats": [{"role": "Architecture", "lean": "agree"}]}},
            "cost_usd": 0.01, "duration_ms": 1000, "service": "test", "rules": {"folder_id": None, "seats": ["Architecture"]}}


def test_records_select_and_placement():
    import psycopg
    with psycopg.connect(DB, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS council_runs CASCADE")

    async def go():
        rec = council_app.Records(DB)
        a, b, c = (str(uuid.uuid4()) for _ in range(3))
        await rec.save(run(a, "Should we use Git?", "Use Git"))
        await rec.save(run(b, "Which reserve ratio?", "Hold 102%"))
        await rec.save(run(c, "Hidden", "Not selected"))
        got, more = await rec.select([a, b], None, 10, 0)
        assert [x["id"] for x in got] == [b, a] and not more
        assert got[0]["lean_seats"] == [{"role": "Architecture", "model": "m-a", "lean": "agree"}]
        got, more = await rec.select([a, b], "reserve", 10, 0)
        assert [x["id"] for x in got] == [b]
        got, more = await rec.select([a, b], None, 1, 0)
        assert len(got) == 1 and more
        assert {r["run_id"] for r in await rec.unplaced()} == {a, b, c}
        await rec.mark_placed(a)
        assert {r["run_id"] for r in await rec.unplaced()} == {b, c}
        assert (await rec.get(a))["rules"]["seats"] == ["Architecture"]
        ops = await rec.list(10)
        assert len(ops) == 3 and all(x["has_verdict"] for x in ops)
        assert not any(k in x for x in ops for k in ("brief", "verdict", "leans"))  # no text for the scripts
        rep = await rec.unreported()
        assert {r["run_id"] for r in rep} == {a, b, c}
        one = next(r for r in rep if r["run_id"] == a)
        assert one["answers"][0] == {"model": "m-a", "kind": "seat", "role": "Architecture", "ok": True,
                                     "input_tokens": 0, "output_tokens": 0, "seconds": 0}
        await rec.mark_reported([a, b])
        assert [r["run_id"] for r in await rec.unreported()] == [c]
        got = await rec.get(a)
        assert got["scenario"] is None and got["rounds"] == [] and got["calls"] == {} and got["final"] is None
        assert await rec.set_call(a, 0, {"state": "accepted"}) == {"0": {"state": "accepted"}}
        assert await rec.set_call(a, 1, {"state": "rejected"}) == {"0": {"state": "accepted"}, "1": {"state": "rejected"}}
        assert await rec.set_call(a, 0, None) == {"1": {"state": "rejected"}}
        await rec.set_final(a, {"text": "Decision"})
        assert (await rec.get(a))["final"] == {"text": "Decision"}
        full = run(str(uuid.uuid4()), "Full", "V")
        full.update({"scenario": "full", "rounds": [{"round": 2, "answers": [{"role": "Architecture", "ok": True}]}]})
        await rec.save(full)
        got = await rec.get(full["id"])
        assert got["scenario"] == "full" and got["rounds"][0]["round"] == 2
        # Phase 7.2: the summary says how the council worked and how far the calls have got
        pts = run(str(uuid.uuid4()), "Points", "V")
        pts["scenario"] = "focused"
        pts["clerk"]["structure"]["points"] = [{"text": "p1"}, {"text": "p2"}, {"text": "p3"}]
        await rec.save(pts)
        await rec.set_call(pts["id"], 0, {"state": "accepted"})
        await rec.set_call(pts["id"], 2, {"state": "edited", "wording": "w"})
        got, _ = await rec.select([pts["id"], a], None, 10, 0)
        one = next(x for x in got if x["id"] == pts["id"])
        assert one["scenario"] == "focused" and one["points"] == 3 and one["open_calls"] == 1 and one["final"] is False
        assert one["calls"] == {"accepted": 1, "edited": 1, "rejected": 0}
        old = next(x for x in got if x["id"] == a)
        assert old["scenario"] is None and old["points"] == 0 and old["open_calls"] == 0 and old["final"] is True
    asyncio.run(go())
