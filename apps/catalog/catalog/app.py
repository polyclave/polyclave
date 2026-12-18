"""Polyclave catalog service: the models a council can use, what each costs and keeps, how long
its answers typically are and take, the estimate for a council before it is convened, and the
month's budget. Phase 7.1 step 2, ADR 0022: the catalog owns this business logic and its own
database.

- Models, prices and data terms come from the model gateway (GET /model/info), which is built
  from platform/charts/models/values.yaml: one place for each setting. The catalog keeps a copy,
  refreshed every 10 minutes, so estimates work while the gateway restarts.
- Typical answers come from the council: after each run it reports each answer's tokens and time
  and the run's cost (counts only, never text).
- The budget is the council's monthly limit (CATALOG_BUDGET_USD, the council key's maxUsd in the
  models chart) less what the council's runs cost this calendar month. The gateway enforces the
  hard limit; the catalog's check stops a run before it starts.

Internal only. Callers hold CATALOG_API_KEY (the council service and the council front end).
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .rules import HISTORY, Refused, estimate, keeps_label, keeps_nothing, seat_about, typical

log = logging.getLogger("catalog")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
VERSION = os.environ.get("CATALOG_VERSION", "dev")
REFRESH_SECONDS = 600

SCHEMA = """
-- The gateway's models, as last read (GET /model/info). Prices per 1M tokens.
CREATE TABLE IF NOT EXISTS models (
  name         text PRIMARY KEY,
  maker        text,
  seat         text,
  data_terms   text,
  usd_in       numeric(12, 4) NOT NULL DEFAULT 0,
  usd_out      numeric(12, 4) NOT NULL DEFAULT 0,
  active       boolean NOT NULL DEFAULT true,
  updated_at   timestamptz NOT NULL DEFAULT now()
);
-- One row per council run: its cost, for the month's budget. Reported by the council once.
CREATE TABLE IF NOT EXISTS runs (
  run_id     uuid PRIMARY KEY,
  user_ref   text,
  cost_usd   numeric(12, 6) NOT NULL DEFAULT 0,
  at         timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_at ON runs (at);
-- Each answer in a run: counts and times only, never text. Typical answers come from here.
CREATE TABLE IF NOT EXISTS answers (
  run_id         uuid NOT NULL REFERENCES runs(run_id),
  n              integer NOT NULL,
  model          text NOT NULL,
  kind           text NOT NULL CHECK (kind IN ('seat', 'clerk')),
  role           text,
  input_tokens   integer NOT NULL DEFAULT 0,
  output_tokens  integer NOT NULL DEFAULT 0,
  seconds        numeric(8, 1) NOT NULL DEFAULT 0,
  ok             boolean NOT NULL,
  at             timestamptz NOT NULL,
  PRIMARY KEY (run_id, n)
);
CREATE INDEX IF NOT EXISTS answers_model ON answers (model, at DESC);
"""


class Settings:
    def __init__(self) -> None:
        e = os.environ
        self.api_key = e.get("CATALOG_API_KEY", "")
        self.database_url = e.get("DATABASE_URL", "")
        self.gateway_url = e.get("GATEWAY_URL", "http://litellm.models.svc:4000").rstrip("/")
        self.gateway_key = e.get("GATEWAY_KEY", "")
        self.budget_usd = float(e.get("CATALOG_BUDGET_USD", "100"))
        missing = [k for k, v in {"CATALOG_API_KEY": self.api_key, "GATEWAY_KEY": self.gateway_key}.items() if not v]
        if missing:
            raise RuntimeError("missing settings: " + ", ".join(missing))


class Store:
    """The catalog's tables in PostgreSQL."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.ready = False

    async def conn(self):
        import psycopg  # imported here so the rules can be tested without a database driver
        if not self.ready:
            async with await psycopg.AsyncConnection.connect(self.url, connect_timeout=10) as c:
                await c.execute(SCHEMA)
                await c.commit()
            self.ready = True
        return await psycopg.AsyncConnection.connect(self.url, connect_timeout=10)

    async def ping(self) -> None:
        async with await self.conn() as c:
            await c.execute("SELECT 1")

    async def put_models(self, rows: list[dict[str, Any]]) -> int:
        """The gateway's list replaces the copy: new and changed models are written, missing ones
        are marked inactive (kept, so old records still name them)."""
        async with await self.conn() as c:
            for m in rows:
                await c.execute(
                    "INSERT INTO models (name, maker, seat, data_terms, usd_in, usd_out, active, updated_at)"
                    " VALUES (%s, %s, %s, %s, %s, %s, true, now()) ON CONFLICT (name) DO UPDATE SET"
                    " maker = EXCLUDED.maker, seat = EXCLUDED.seat, data_terms = EXCLUDED.data_terms,"
                    " usd_in = EXCLUDED.usd_in, usd_out = EXCLUDED.usd_out, active = true, updated_at = now()",
                    (m["name"], m["maker"], m["seat"], m["data_terms"], m["usd_in"], m["usd_out"]))
            await c.execute("UPDATE models SET active = false WHERE NOT (name = ANY(%s))", ([m["name"] for m in rows],))
            await c.commit()
        return len(rows)

    async def models(self) -> dict[str, dict[str, Any]]:
        async with await self.conn() as c:
            cur = await c.execute("SELECT name, maker, seat, data_terms, usd_in, usd_out, active, updated_at FROM models")
            rows = await cur.fetchall()
            cur = await c.execute(
                "SELECT model, ok, output_tokens, seconds FROM ("
                " SELECT model, ok, output_tokens, seconds, row_number() OVER (PARTITION BY model ORDER BY at DESC) AS k"
                " FROM answers) a WHERE k <= %s ORDER BY model, k", (HISTORY,))
            hist: dict[str, list[dict[str, Any]]] = {}
            for m, ok, out, sec in await cur.fetchall():
                hist.setdefault(m, []).append({"ok": ok, "output_tokens": out, "seconds": float(sec)})
        return {r[0]: {"name": r[0], "maker": r[1], "seat": r[2], "data_terms": r[3], "keeps": keeps_label(r[3]),
                       "keeps_nothing": keeps_nothing(r[3]), "usd_in": float(r[4]), "usd_out": float(r[5]),
                       "active": r[6], "updated_at": r[7].isoformat(), "typical": typical(hist.get(r[0], []))}
                for r in rows}

    async def report(self, run: dict[str, Any]) -> bool:
        """One run's cost and answers; a run already reported changes nothing."""
        async with await self.conn() as c:
            cur = await c.execute("INSERT INTO runs (run_id, user_ref, cost_usd, at) VALUES (%s, %s, %s, %s)"
                                  " ON CONFLICT (run_id) DO NOTHING",
                                  (run["run_id"], run["user"], run["cost_usd"], run["at"]))
            if cur.rowcount != 1:
                await c.commit()
                return False
            for n, a in enumerate(run["answers"]):
                await c.execute(
                    "INSERT INTO answers (run_id, n, model, kind, role, input_tokens, output_tokens, seconds, ok, at)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (run["run_id"], n, a["model"], a["kind"], a["role"], a["input_tokens"], a["output_tokens"],
                     a["seconds"], a["ok"], run["at"]))
            await c.commit()
        return True

    async def spent_this_month(self, user: str | None = None) -> float:
        """What the council's runs cost this calendar month (UTC): all of them, or one person's."""
        q = ("SELECT coalesce(sum(cost_usd), 0) FROM runs"
             " WHERE at >= date_trunc('month', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'")
        async with await self.conn() as c:
            cur = await c.execute(q + (" AND user_ref = %s" if user else ""), (user,) if user else ())
            return float((await cur.fetchone())[0])


def _uuid(value: Any) -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise Refused(400, "run_id is not an id")


def _num(v: Any, kind=float) -> Any:
    try:
        return max(0, kind(v or 0))
    except (TypeError, ValueError):
        raise Refused(400, "counts and times are numbers")


def clean_run(body: Any) -> dict[str, Any]:
    """A reported run, checked: counts and times only. Any text sent along is dropped."""
    if not isinstance(body, dict):
        raise Refused(400, "a run: {run_id, user, at, cost_usd, answers}")
    answers = body.get("answers") or []
    if not isinstance(answers, list) or len(answers) > 40:
        raise Refused(400, "answers: a list of at most 40")
    at = body.get("at")
    try:
        at = datetime.fromisoformat(str(at)) if at else datetime.now(timezone.utc)
    except ValueError:
        raise Refused(400, "at: an ISO time")
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    out = []
    for a in answers:
        if not isinstance(a, dict) or not a.get("model"):
            raise Refused(400, "each answer: {model, kind, role, input_tokens, output_tokens, seconds, ok}")
        out.append({"model": str(a["model"])[:120], "kind": "clerk" if a.get("kind") == "clerk" else "seat",
                    "role": (str(a.get("role"))[:40] if a.get("role") else None),
                    "input_tokens": _num(a.get("input_tokens"), int), "output_tokens": _num(a.get("output_tokens"), int),
                    "seconds": round(_num(a.get("seconds")), 1), "ok": bool(a.get("ok"))})
    return {"run_id": _uuid(body.get("run_id")), "user": (str(body["user"])[:120] if body.get("user") else None),
            "cost_usd": _num(body.get("cost_usd")), "at": at, "answers": out}


def gateway_models(data: Any) -> list[dict[str, Any]]:
    """The models in the gateway's GET /model/info answer, with prices per 1M tokens."""
    rows = []
    for d in (data or {}).get("data") or []:
        name = d.get("model_name")
        if not name:
            continue
        info, params = d.get("model_info") or {}, d.get("litellm_params") or {}

        def per_m(key: str) -> float:
            v = info.get(key)
            if v is None:
                v = params.get(key)
            return round(float(v or 0) * 1_000_000, 4)

        seat = info.get("seat")
        rows.append({"name": str(name), "maker": info.get("maker"), "seat": str(seat) if seat is not None else None,
                     "data_terms": info.get("data_terms"),
                     "usd_in": per_m("input_cost_per_token"), "usd_out": per_m("output_cost_per_token")})
    return rows


class Catalog:
    def __init__(self, s: Settings, store: Store, client: httpx.AsyncClient) -> None:
        self.s, self.store, self.client = s, store, client

    async def refresh(self) -> int:
        r = await self.client.get(f"{self.s.gateway_url}/model/info",
                                  headers={"Authorization": f"Bearer {self.s.gateway_key}"}, timeout=20)
        r.raise_for_status()
        rows = gateway_models(r.json())
        if not rows:
            raise RuntimeError("the gateway listed no models")
        return await self.store.put_models(rows)

    async def budget(self, user: str | None = None) -> dict[str, Any]:
        spent = await self.store.spent_this_month()
        out = {"limit_usd": self.s.budget_usd, "spent_usd": round(spent, 4),
               "left_usd": round(max(0.0, self.s.budget_usd - spent), 4),
               "month": datetime.now(timezone.utc).strftime("%Y-%m")}
        if user:
            out["you_usd"] = round(await self.store.spent_this_month(user), 4)
        return out


async def keep_fresh(cat: Catalog, every: float = REFRESH_SECONDS) -> None:
    """Reads the gateway's models now and every 10 minutes; a failure keeps the last copy."""
    while True:
        try:
            n = await cat.refresh()
            log.info("models refreshed from the gateway: %d", n)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.warning("models not refreshed (keeping the last copy): %s", type(e).__name__)
        await asyncio.sleep(every)


def create_app(settings: Settings | None = None, store: Store | None = None,
               transport: httpx.AsyncBaseTransport | None = None, refresh: bool = True) -> FastAPI:
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = settings or Settings()
        state["settings"] = s
        state["client"] = httpx.AsyncClient(transport=transport) if transport else httpx.AsyncClient()
        state["catalog"] = Catalog(s, store or Store(s.database_url), state["client"])
        task = asyncio.create_task(keep_fresh(state["catalog"])) if refresh else None
        log.info("catalog %s ready", VERSION)
        yield
        if task:
            task.cancel()
        await state["client"].aclose()

    app = FastAPI(title="Polyclave catalog", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)

    def authorize(request: Request) -> None:
        got = request.headers.get("authorization", "")
        want = f"Bearer {state['settings'].api_key}"
        if not hmac.compare_digest(got.encode(), want.encode()):
            raise HTTPException(401, "invalid or missing key")

    def cat() -> Catalog:
        return state["catalog"]

    async def body_of(request: Request) -> Any:
        try:
            return await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")

    @app.exception_handler(Refused)
    async def refused(request: Request, exc: Refused):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        try:
            await cat().store.ping()
        except Exception as e:
            return JSONResponse({"status": "database unavailable", "error": type(e).__name__}, status_code=503)
        return {"status": "ok", "version": VERSION}

    @app.get("/v1/models")
    async def models(request: Request, all: bool = False, brief_chars: int | None = None):
        """The models a seat can use: maker, price per 1M tokens, what the provider keeps, typical
        answer. The clerk's model is marked (seat "clerk"). Inactive ones only with ?all=true. With
        ?brief_chars=N each also says what one seat on it typically costs for that brief."""
        authorize(request)
        ms = await cat().store.models()
        out = [{k: m[k] for k in ("name", "maker", "seat", "keeps", "keeps_nothing", "usd_in", "usd_out", "active",
                                  "typical")} for m in ms.values() if all or m["active"]]
        if brief_chars is not None:
            for m in out:
                m["this_brief_usd"] = seat_about(ms[m["name"]], min(max(0, brief_chars), 1_000_000))
        out.sort(key=lambda m: (m["seat"] == "clerk", m["seat"] or "~", m["name"]))
        return {"models": out}

    @app.post("/v1/models/refresh")
    async def refresh_models(request: Request):
        authorize(request)
        try:
            return {"models": await cat().refresh()}
        except Exception as e:
            raise HTTPException(502, f"the gateway did not list its models ({type(e).__name__})")

    @app.get("/v1/budget")
    async def budget(request: Request, user: str | None = None):
        """The month's limit, spent and left; with ?user= also what that person's runs cost."""
        authorize(request)
        return await cat().budget(user[:120] if user else None)

    @app.post("/v1/estimate")
    async def estimate_run(request: Request):
        authorize(request)
        body = await body_of(request)
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be a JSON object")
        ms = await cat().store.models()
        return estimate(ms, body, await cat().budget())

    @app.post("/v1/runs")
    async def report(request: Request):
        """From the council: one run or a list (its cost and each answer's counts and time). A run
        already reported changes nothing."""
        authorize(request)
        body = await body_of(request)
        rows = body if isinstance(body, list) else [body]
        if len(rows) > 500:
            raise HTTPException(413, "at most 500 runs a call")
        n = 0
        for r in [clean_run(x) for x in rows]:
            n += await cat().store.report(r)
        return {"reported": n}

    return app


app = create_app() if os.environ.get("CATALOG_NO_APP") != "1" else None
