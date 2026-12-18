"""Polyclave council service.

One brief goes to every council seat at once, each answering from its own role; then the clerk
writes a summary of where the seats agree, where they differ, and what to do. Every run is kept
as a decision record in PostgreSQL.

To LibreChat it looks like one OpenAI-compatible model named "council" (and "clerk", used for
conversation titles). It reaches models only through the model gateway, with its own key.
Prompt and answer text is never written to the logs; only run ids, counts, costs and timings.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, AsyncIterator

import httpx
import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse


log = logging.getLogger("council")
logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # request lines add nothing; never log bodies

VERSION = os.environ.get("COUNCIL_VERSION", "dev")
CONFIG_PATH = os.environ.get("COUNCIL_CONFIG", "/etc/council/council.yaml")
KEEPALIVE_SECONDS = 15


# ------------------------------------------------------------------ configuration

def load_config(path: str = CONFIG_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    seats = cfg.get("seats") or []
    if not seats:
        raise ValueError("council.yaml: no seats")
    for s in seats:
        for k in ("model", "role", "prompt"):
            if not s.get(k):
                raise ValueError(f"council.yaml: a seat is missing {k}")
    if not (cfg.get("clerk") or {}).get("model"):
        raise ValueError("council.yaml: clerk.model is missing")
    limits = cfg.setdefault("limits", {})
    limits.setdefault("seatMaxTokens", 4000)
    limits.setdefault("clerkMaxTokens", 6000)
    limits.setdefault("retryMaxTokens", 12000)
    limits.setdefault("timeoutSeconds", 300)
    limits.setdefault("maxBriefChars", 60000)
    limits.setdefault("concurrentRuns", 2)
    return cfg


class Settings:
    def __init__(self) -> None:
        self.api_key = os.environ.get("COUNCIL_API_KEY", "")
        self.gateway_url = os.environ.get("GATEWAY_URL", "http://litellm.models.svc:4000").rstrip("/")
        self.gateway_key = os.environ.get("GATEWAY_KEY", "")
        self.database_url = os.environ.get("DATABASE_URL", "")
        # the library service (ADR 0022): folders, their rules, and where each record sits
        self.library_url = os.environ.get("LIBRARY_URL", "http://library.library.svc:8000").rstrip("/")
        self.library_key = os.environ.get("LIBRARY_API_KEY", "")
        # the catalog service (ADR 0022): models, prices, typical answers, estimates and the budget
        self.catalog_url = os.environ.get("CATALOG_URL", "http://catalog.catalog.svc:8000").rstrip("/")
        self.catalog_key = os.environ.get("CATALOG_API_KEY", "")
        self.config = load_config()
        if not self.api_key or not self.gateway_key:
            raise RuntimeError("COUNCIL_API_KEY and GATEWAY_KEY must be set")


# ------------------------------------------------------------------ decision records

SCHEMA = """
CREATE TABLE IF NOT EXISTS council_runs (
  id           uuid PRIMARY KEY,
  created_at   timestamptz NOT NULL DEFAULT now(),
  user_ref     text,
  status       text NOT NULL,
  brief        jsonb NOT NULL,
  seats        jsonb NOT NULL,
  clerk        jsonb NOT NULL,
  cost_usd     numeric(12, 6) NOT NULL,
  duration_ms  integer NOT NULL,
  service      text NOT NULL
);
CREATE INDEX IF NOT EXISTS council_runs_created_at ON council_runs (created_at DESC);
-- the folder rules that applied to the run (a copy kept with the record)
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS rules jsonb;
-- whether the library has been told where the record sits (ADR 0022). Records from before the
-- library were moved there by 66-move-folders-to-library.sh, so they start as placed.
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS placed boolean NOT NULL DEFAULT true;
ALTER TABLE council_runs ALTER COLUMN placed SET DEFAULT false;
-- whether the catalog has been told the run's cost and answer counts (Phase 7.1 step 2). Earlier
-- runs start as not reported, so the catalog learns typical answers and this month's spend from them.
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS reported boolean NOT NULL DEFAULT false;
-- Phase 7.1 scenarios: how the council worked (one, draft, focused, full; null: the whole council,
-- as before), round 2 of a full council, the person's call on each point, and the final decision
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS scenario text;
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS rounds jsonb;
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS calls jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS final jsonb;
"""


class Records:
    """Decision records in PostgreSQL (one row per council run)."""

    def __init__(self, url: str) -> None:
        self.url = url
        self.ready = False

    async def _conn(self):
        import psycopg  # imported here so tests can run without a database driver installed
        return await psycopg.AsyncConnection.connect(self.url, connect_timeout=10)

    async def ensure_schema(self) -> None:
        if self.ready:
            return
        async with await self._conn() as conn:
            await conn.execute(SCHEMA)
            await conn.commit()
        self.ready = True

    async def ping(self) -> None:
        async with await self._conn() as conn:
            await conn.execute("SELECT 1")

    async def save(self, run: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb
        await self.ensure_schema()
        async with await self._conn() as conn:
            await conn.execute(
                "INSERT INTO council_runs (id, user_ref, status, brief, seats, clerk, cost_usd, duration_ms, service,"
                " rules, placed, scenario, rounds) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, false, %s, %s)",
                (run["id"], run.get("user"), run["status"], Jsonb(run["brief"]), Jsonb(run["seats"]),
                 Jsonb(run["clerk"]), run["cost_usd"], run["duration_ms"], run["service"],
                 Jsonb(run["rules"]) if run.get("rules") else None, run.get("scenario"),
                 Jsonb(run["rounds"]) if run.get("rounds") else None))
            await conn.commit()

    async def mark_placed(self, run_id: str) -> None:
        async with await self._conn() as conn:
            await conn.execute("UPDATE council_runs SET placed = true WHERE id = %s", (run_id,))
            await conn.commit()

    async def mark_reported(self, run_ids: list[str]) -> None:
        async with await self._conn() as conn:
            await conn.execute("UPDATE council_runs SET reported = true WHERE id = ANY(%s::uuid[])", (run_ids,))
            await conn.commit()

    async def unreported(self, limit: int = 200) -> list[dict[str, Any]]:
        """Runs the catalog has not been told about yet, as reports: counts and times only."""
        await self.ensure_schema()
        async with await self._conn() as conn:
            cur = await conn.execute("SELECT id, user_ref, created_at, cost_usd, seats, clerk FROM council_runs"
                                     " WHERE NOT reported ORDER BY created_at LIMIT %s", (limit,))
            rows = await cur.fetchall()
        return [catalog_report(str(r[0]), r[1], r[2].isoformat(), float(r[3]), r[4] or [], r[5] or {}) for r in rows]

    async def unplaced(self, limit: int = 100) -> list[dict[str, Any]]:
        """Records the library has not been told about yet (it was down when they were kept)."""
        await self.ensure_schema()
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT id, user_ref, created_at, cost_usd, clerk->'structure'->>'verdict', rules->>'folder_id'"
                " FROM council_runs WHERE NOT placed ORDER BY created_at LIMIT %s", (limit,))
            rows = await cur.fetchall()
        return [{"run_id": str(r[0]), "owner": r[1], "created_at": r[2].isoformat(), "cost_usd": float(r[3]),
                 "verdict": r[4], "folder_id": r[5], "tags": []} for r in rows]

    async def select(self, ids: list[str], q: str | None, limit: int, offset: int) -> tuple[list[dict[str, Any]], bool]:
        """Summaries of these records, newest first, optionally searched by brief and verdict. Which
        ids a person may see is the library's answer; this only reads the records."""
        await self.ensure_schema()
        if not ids:
            return [], False
        where, args = ["id = ANY(%s::uuid[])"], [ids]
        if q:
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            where.append("(brief::text ILIKE %s OR coalesce(clerk->'structure'->>'verdict', '') ILIKE %s)")
            args += [like, like]
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT id, created_at, status, jsonb_array_length(seats),"
                " (SELECT count(*) FROM jsonb_array_elements(seats) s WHERE s->>'ok' = 'true'),"
                " cost_usd, duration_ms, user_ref, clerk->'structure', brief,"
                " (SELECT jsonb_object_agg(s->>'role', s->>'model') FROM jsonb_array_elements(seats) s),"
                " scenario, coalesce(jsonb_array_length(clerk->'structure'->'points'), 0), calls, final IS NOT NULL"
                " FROM council_runs WHERE " + " AND ".join(where) + " ORDER BY created_at DESC LIMIT %s OFFSET %s",
                (*args, limit + 1, offset))
            rows = await cur.fetchall()
        out = []
        for r in rows[:limit]:
            d = summarize_row(r[:10])
            models = r[10] or {}
            # which seat each colored bar is, for the label shown on hover
            d["lean_seats"] = [{"role": role, "model": models.get(role), "lean": lean}
                               for role, lean in zip(d.pop("lean_roles"), d["leans"])]
            # Phase 7.2: how the council worked and how far the person's calls have got (counts only)
            calls = r[13] if isinstance(r[13], dict) else {}
            tally = {k: sum(1 for c in calls.values() if isinstance(c, dict) and c.get("state") == k)
                     for k in ("accepted", "edited", "rejected")}
            d.update({"scenario": r[11], "points": int(r[12] or 0), "calls": tally,
                      "open_calls": max(0, int(r[12] or 0) - sum(tally.values())), "final": bool(r[14])})
            out.append(d)
        return out, len(rows) > limit

    async def list(self, limit: int) -> list[dict[str, Any]]:
        await self.ensure_schema()
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT id, created_at, status, jsonb_array_length(seats),"
                " (SELECT count(*) FROM jsonb_array_elements(seats) s WHERE s->>'ok' = 'true'),"
                " cost_usd, duration_ms, user_ref, clerk->'structure', brief"
                " FROM council_runs ORDER BY created_at DESC LIMIT %s", (limit,))
            rows = await cur.fetchall()
        # for the operator scripts: no brief or verdict text, because the council does not know which
        # records sit in private folders (the library does)
        out = []
        for r in rows:
            x = summarize_row(r)
            x["has_verdict"] = bool(x.pop("verdict"))
            for k in ("brief", "leans", "lean_roles"):
                x.pop(k)
            out.append(x)
        return out

    async def get(self, run_id: str) -> dict[str, Any] | None:
        await self.ensure_schema()
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT id, created_at, user_ref, status, brief, seats, clerk, cost_usd, duration_ms, service,"
                " rules, scenario, rounds, calls, final FROM council_runs WHERE id = %s", (run_id,))
            r = await cur.fetchone()
        if not r:
            return None
        return {"id": str(r[0]), "created_at": r[1].isoformat(), "user": r[2], "status": r[3], "brief": r[4],
                "seats": r[5], "clerk": r[6], "cost_usd": float(r[7]), "duration_ms": r[8], "service": r[9],
                "rules": r[10], "scenario": r[11], "rounds": r[12] or [], "calls": r[13] or {}, "final": r[14]}

    async def set_call(self, run_id: str, n: int, call: dict[str, Any] | None) -> dict[str, Any]:
        """The person's call on point n (None takes it back); returns every call on the record."""
        from psycopg.types.json import Jsonb
        async with await self._conn() as conn:
            if call is None:
                cur = await conn.execute("UPDATE council_runs SET calls = calls - %s WHERE id = %s RETURNING calls",
                                         (str(n), run_id))
            else:
                cur = await conn.execute("UPDATE council_runs SET calls = calls || %s WHERE id = %s RETURNING calls",
                                         (Jsonb({str(n): call}), run_id))
            row = await cur.fetchone()
            await conn.commit()
        return row[0] if row else {}

    async def set_final(self, run_id: str, final: dict[str, Any]) -> None:
        from psycopg.types.json import Jsonb
        async with await self._conn() as conn:
            await conn.execute("UPDATE council_runs SET final = %s WHERE id = %s", (Jsonb(final), run_id))
            await conn.commit()


def summarize_row(r: tuple) -> dict[str, Any]:
    st = r[8] if isinstance(r[8], dict) else None
    brief = next((m.get("content", "") for m in (r[9] or []) if isinstance(m, dict) and m.get("role") == "user"), "")
    return {"id": str(r[0]), "created_at": r[1].isoformat(), "status": r[2], "seats": r[3],
            "seats_answered": r[4], "cost_usd": float(r[5]), "duration_ms": r[6], "user": r[7],
            "verdict": (st or {}).get("verdict"), "brief": brief[:200],
            "leans": [x.get("lean") for x in (st or {}).get("seats", [])],
            "lean_roles": [x.get("role") for x in (st or {}).get("seats", [])]}


# ------------------------------------------------------------------ talking to the gateway

def _text_of(message: dict[str, Any]) -> str:
    """Message content as plain text (OpenAI content may be a list of parts)."""
    c = message.get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text")
    return ""


async def call_model(client: httpx.AsyncClient, s: Settings, model: str, messages: list[dict[str, Any]],
                     max_tokens: int, user: str | None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """One answer from the gateway. Reasoning models spend part of max_tokens thinking; when one
    runs out before writing anything, it is asked once more with twice the room. `extra` adds
    request fields (such as response_format); if the gateway refuses them, the call is made without."""
    res = await _call_once(client, s, model, messages, max_tokens, user, extra)
    if extra and not res["ok"] and str(res.get("error", "")).startswith("HTTP 400"):
        res = await _call_once(client, s, model, messages, max_tokens, user)
    if not res["ok"] and res.get("finish_reason") == "length" and res.get("error") == "empty answer":
        bigger = min(max_tokens * 2, s.config["limits"]["retryMaxTokens"])
        if bigger > max_tokens:
            first_cost, first_seconds = res.get("cost_usd", 0.0), res.get("seconds", 0.0)
            res = await _call_once(client, s, model, messages, bigger, user, extra)
            res["cost_usd"] = float(res.get("cost_usd") or 0) + float(first_cost or 0)
            res["seconds"] = round(float(res.get("seconds") or 0) + float(first_seconds or 0), 1)
            res["retried"] = True
    if not res["ok"] and res.get("error") == "empty answer" and res.get("finish_reason") == "length":
        res["error"] = "ran out of room while thinking (raise seatMaxTokens or clerkMaxTokens)"
    return res


async def _call_once(client: httpx.AsyncClient, s: Settings, model: str, messages: list[dict[str, Any]],
                     max_tokens: int, user: str | None, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    started = time.monotonic()
    body: dict[str, Any] = {"model": model, "messages": messages, "max_tokens": max_tokens, **(extra or {})}
    if user:
        body["user"] = user
    try:
        r = await client.post(f"{s.gateway_url}/v1/chat/completions", json=body,
                              headers={"Authorization": f"Bearer {s.gateway_key}"},
                              timeout=s.config["limits"]["timeoutSeconds"])
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"{type(e).__name__}", "seconds": round(time.monotonic() - started, 1)}
    seconds = round(time.monotonic() - started, 1)
    if r.status_code != 200:
        try:
            detail = r.json().get("error", {})
            detail = detail.get("message", "") if isinstance(detail, dict) else str(detail)
        except ValueError:
            detail = r.text
        return {"ok": False, "error": f"HTTP {r.status_code}: {detail[:200]}", "seconds": seconds}
    d = r.json()
    choice = (d.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    text = (_text_of(msg) or "").strip()
    usage = d.get("usage") or {}
    try:
        cost = float(r.headers.get("x-litellm-response-cost") or 0)
    except ValueError:
        cost = 0.0
    return {"ok": bool(text), "text": text, "error": None if text else "empty answer",
            "finish_reason": choice.get("finish_reason"), "max_tokens": max_tokens,
            "input_tokens": usage.get("prompt_tokens", 0), "output_tokens": usage.get("completion_tokens", 0),
            "cost_usd": cost, "seconds": seconds}


# ------------------------------------------------------------------ the council run

PREAMBLE = (
    "You hold one seat on a council of {n} reviewers, each a different model with a different role. "
    "Your role: {role}. Answer only from that role; the other seats cover the rest. Be specific to the "
    "brief, say plainly what you are unsure of or would need to check, and keep to about {words} words. "
    "Use short Markdown headings or bullets only where they help."
)


def seat_messages(cfg: dict[str, Any], seat: dict[str, Any], convo: list[dict[str, Any]],
                  n: int | None = None) -> list[dict[str, Any]]:
    n = n or len(cfg["seats"])
    words = cfg["limits"].get("seatWords", 400)
    system = PREAMBLE.format(n=n, role=seat["role"], words=words) + "\n\n" + seat["prompt"].strip()
    extra = [_text_of(m) for m in convo if m.get("role") == "system" and _text_of(m)]
    if extra:
        system += "\n\nInstructions from the person who wrote the brief:\n" + "\n".join(extra)
    msgs = [{"role": "system", "content": system}]
    msgs += [{"role": m["role"], "content": _text_of(m)} for m in convo if m.get("role") in ("user", "assistant")]
    return msgs


def round2_text(round2: list[dict[str, Any]] | None) -> str:
    if not round2:
        return ""
    return "\n\nRound 2, the cross-examination (each seat challenged one claim):\n\n" + "\n\n".join(
        f"### {r['role']} ({r['model']})\n{r['text'] if r['ok'] else '(no answer)'}" for r in round2)


def clerk_messages(cfg: dict[str, Any], convo: list[dict[str, Any]], results: list[dict[str, Any]],
                   round2: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    transcript = "\n\n".join(f"{'Person' if m['role'] == 'user' else 'Council'}: {_text_of(m)}"
                             for m in convo if m.get("role") in ("user", "assistant"))
    answers = "\n\n".join(
        f"### {r['role']} ({r['model']})\n{r['text'] if r['ok'] else '(no answer: ' + str(r['error']) + ')'}"
        for r in results)
    return [
        {"role": "system", "content": cfg["clerk"]["prompt"].strip()},
        {"role": "user", "content": f"The brief and the conversation so far:\n\n{transcript}\n\n"
                                    f"The seats' answers to the latest message:\n\n{answers}{round2_text(round2)}"},
    ]


STRUCTURE_PROMPT = """You turn a council's answers into data for its decision record. Reply with ONE JSON object
and nothing else, in this shape:
{"verdict": "the council's answer in one sentence of at most 16 words",
 "seats": [{"role": "<role exactly as given>", "stance": "<2 or 3 words>", "lean": "agree|disagree|caution",
            "point": "<the seat's main point, at most 14 words>"}],
 "claims": [{"text": "<a claim the seats argued about, at most 10 words>",
             "marks": {"<role>": "agree|disagree|silent"}}],
 "steps": [{"title": "<what to do, at most 12 words>", "risk": "<its main risk, at most 12 words>"}],
 "open_questions": ["<what must be checked before deciding, at most 20 words>"],
 "points": [{"text": "<a point the person could adopt as part of the decision, at most 16 words>",
             "backers": ["<role>"],
             "scores": {"evidence": 1-5, "feasibility": 1-5, "cost": 1-5},
             "challenge": {"by": "<the role that challenged it, or empty>", "text": "<the challenge, at most 30 words, or empty>"}}]}
"lean" is relative to the verdict. One entry in "seats" per seat that answered. 3 to 5 claims, every role
marked in each. 2 to 4 steps in order. 0 to 3 open questions. 3 to 6 points, the most important first.
Scores are whole numbers from 1 to 5: evidence (how well supported), feasibility (how practical), cost
(the cost to act on it; 5 is cheapest). A point's challenge comes from round 2 or from a check of a
draft, when there was one. Use only what the seats and the clerk said."""


def _json_object(text: str) -> tuple[dict[str, Any] | None, str]:
    """The first JSON object in a reply with a verdict, and why there is none. Skips thinking
    blocks and code fences and tries every opening brace, so text around the object does no harm."""
    while "<think>" in text and "</think>" in text:
        text = text[:text.index("<think>")] + text[text.index("</think>") + 8:]
    dec, found_any, i = json.JSONDecoder(), False, text.find("{")
    while i >= 0:
        try:
            d, _ = dec.raw_decode(text, i)
        except ValueError:
            d = None
        if isinstance(d, dict):
            found_any = True
            d = {str(k).lower(): v for k, v in d.items()}
            if isinstance(d.get("verdict"), str) and d["verdict"].strip():
                return d, ""
        i = text.find("{", i + 1)
    return None, ("a JSON object without a verdict" if found_any else "no JSON object")


def parse_structure(text: str, roles: list[str]) -> dict[str, Any] | None:
    """The clerk's JSON for the record, checked and trimmed; None when it is not usable."""
    return structure_from(text, roles)[0]


def structure_from(text: str, roles: list[str]) -> tuple[dict[str, Any] | None, str]:
    d, why = _json_object(text)
    if d is None:
        return None, why
    lean_ok, mark_ok = {"agree", "disagree", "caution"}, {"agree", "disagree", "silent"}
    seats = [{"role": x["role"], "stance": str(x.get("stance", ""))[:40], "point": str(x.get("point", ""))[:200],
              "lean": x.get("lean") if x.get("lean") in lean_ok else "caution"}
             for x in d.get("seats") or [] if isinstance(x, dict) and x.get("role") in roles]
    claims = []
    for c in (d.get("claims") or [])[:5]:
        if isinstance(c, dict) and isinstance(c.get("text"), str):
            marks = c.get("marks") if isinstance(c.get("marks"), dict) else {}
            claims.append({"text": c["text"][:120],
                           "marks": {r: (marks.get(r) if marks.get(r) in mark_ok else "silent") for r in roles}})
    steps = [{"title": str(x.get("title", ""))[:160], "risk": str(x.get("risk", ""))[:160]}
             for x in (d.get("steps") or [])[:4] if isinstance(x, dict) and x.get("title")]
    questions = [str(q)[:240] for q in (d.get("open_questions") or [])[:3] if isinstance(q, str) and q.strip()]

    def score(v: Any) -> int:
        try:
            return min(5, max(1, int(round(float(v)))))
        except (TypeError, ValueError):
            return 3
    points = []
    for x in (d.get("points") or [])[:6]:
        if not isinstance(x, dict) or not isinstance(x.get("text"), str) or not x["text"].strip():
            continue
        sc = x.get("scores") if isinstance(x.get("scores"), dict) else {}
        ch = x.get("challenge") if isinstance(x.get("challenge"), dict) else {}
        by = ch.get("by") if ch.get("by") in roles else ""
        points.append({"text": x["text"].strip()[:200],
                       "backers": [b for b in (x.get("backers") or []) if b in roles][:8],
                       "scores": {k: score(sc.get(k)) for k in ("evidence", "feasibility", "cost")},
                       "challenge": {"by": by, "text": str(ch.get("text") or "")[:300] if by or ch.get("text") else ""}})
    return {"verdict": d["verdict"].strip()[:200], "seats": seats, "claims": claims, "steps": steps,
            "open_questions": questions, "points": points}, ""


def structure_messages(convo: list[dict[str, Any]], results: list[dict[str, Any]], summary: str,
                       round2: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    brief = "\n\n".join(_text_of(m) for m in convo if m.get("role") == "user")
    answers = "\n\n".join(f"### {r['role']}\n{r['text']}" for r in results if r["ok"])
    return [{"role": "system", "content": STRUCTURE_PROMPT},
            {"role": "user", "content": f"Brief:\n{brief}\n\nSeats' answers:\n\n{answers}{round2_text(round2)}\n\n"
                                        f"Clerk's summary:\n{summary}"}]


def solo_messages(cfg: dict[str, Any], prompt: str, convo: list[dict[str, Any]], extra: str = "") -> list[dict[str, Any]]:
    """A seat of the One model and Draft and check scenarios: its own instructions, not a council role."""
    words = cfg["limits"].get("seatWords", 400)
    system = prompt.strip() + f"\n\nKeep to about {words} words. Use short Markdown headings or bullets only where they help."
    notes = [_text_of(m) for m in convo if m.get("role") == "system" and _text_of(m)]
    if notes:
        system += "\n\nInstructions from the person who wrote the brief:\n" + "\n".join(notes)
    msgs = [{"role": "system", "content": system}]
    msgs += [{"role": m["role"], "content": _text_of(m)} for m in convo if m.get("role") in ("user", "assistant")]
    if extra:
        msgs.append({"role": "user", "content": extra})
    return msgs


def cross_messages(cfg: dict[str, Any], seat: dict[str, Any], convo: list[dict[str, Any]],
                   results: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Round 2 of a full council: a seat reads the other seats' answers and challenges one claim."""
    others = "\n\n".join(f"### {r['role']}\n{r['text']}" for r in results if r["ok"] and r["role"] != seat["role"])
    msgs = seat_messages(cfg, seat, convo)
    msgs[0]["content"] += "\n\n" + cfg["scenarios"]["cross"]["prompt"].strip()
    mine = next((r["text"] for r in results if r["role"] == seat["role"] and r["ok"]), "(you gave no answer)")
    msgs += [{"role": "assistant", "content": mine},
             {"role": "user", "content": f"The other seats' answers:\n\n{others}\n\nNow round 2: your challenge, in the shape given."}]
    return msgs


def run_footer(run_id: str, results: list[dict[str, Any]], cost: float, stored: bool) -> str:
    answered = sum(1 for r in results if r["ok"])
    record = f"Decision record `{run_id}`" if stored else f"Run `{run_id}` (decision record NOT stored)"
    return f"\n\n---\n*{record} · {answered} of {len(results)} seats answered · ${cost:.4f}*\n"


def seat_section(r: dict[str, Any]) -> str:
    body = r["text"] if r["ok"] else f"_No answer: {r['error']}_"
    return f"### {r['role']} · `{r['model']}`\n\n{body}\n\n"


# ------------------------------------------------------------------ the library service (ADR 0022)

class LibraryRefused(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


class LibraryClient:
    """Asks the library for a folder's rules, and tells it where each new record sits."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.s, self.client = settings, client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.s.library_key}"}

    async def rules(self, user: str | None, folder: str | None) -> dict[str, Any]:
        # Unfiled always has the default rules: a brief there runs even while the library restarts
        # (the record is filed when it is back, by reconcile)
        if not folder or folder == "unfiled":
            return {"folder_id": None, "path": "Unfiled", "roles": None, "zero_retention": False, "confidential": False}
        if not self.s.library_key:
            raise LibraryRefused(503, "folders are not set up (no library key)")
        try:
            r = await self.client.get(f"{self.s.library_url}/v1/folders/{folder}/rules",
                                      params={"user": user or ""}, headers=self._headers(), timeout=15)
        except httpx.HTTPError as e:
            raise LibraryRefused(503, f"the library did not answer ({type(e).__name__})")
        if r.status_code != 200:
            try:
                detail = r.json().get("detail", "refused")
            except ValueError:
                detail = "refused"
            raise LibraryRefused(r.status_code if r.status_code < 500 else 503, detail)
        return r.json()

    async def place(self, rows: list[dict[str, Any]]) -> bool:
        if not self.s.library_key or not rows:
            return False
        try:
            r = await self.client.post(f"{self.s.library_url}/v1/placements", json=rows, headers=self._headers(), timeout=15)
            return r.status_code == 200
        except httpx.HTTPError:
            return False


def catalog_report(run_id: str, user: str | None, at: str, cost: float, seats: list[dict[str, Any]],
                   clerk: dict[str, Any]) -> dict[str, Any]:
    """What the catalog learns from a run: its cost and each answer's counts and time, never text."""
    def one(a: dict[str, Any], kind: str) -> dict[str, Any]:
        return {"model": a.get("model"), "kind": kind, "role": a.get("role"), "ok": bool(a.get("ok")),
                "input_tokens": a.get("input_tokens") or 0, "output_tokens": a.get("output_tokens") or 0,
                "seconds": a.get("seconds") or 0}
    answers = [one(a, "seat") for a in seats if a.get("model")]
    if clerk.get("model"):
        answers.append(one(clerk, "clerk"))
    return {"run_id": run_id, "user": user, "at": at, "cost_usd": cost, "answers": answers}


class CatalogClient:
    """Asks the catalog for an estimate before a run, and reports each run's cost and counts after."""

    def __init__(self, settings: "Settings", client: httpx.AsyncClient) -> None:
        self.s, self.client = settings, client

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.s.catalog_key}"}

    async def estimate(self, body: dict[str, Any]) -> dict[str, Any] | None:
        """The catalog's estimate, or None when it cannot be reached (the gateway's monthly limit
        still applies, so a run is not stopped for that)."""
        if not self.s.catalog_key:
            return None
        try:
            r = await self.client.post(f"{self.s.catalog_url}/v1/estimate", json=body, headers=self._headers(), timeout=10)
        except httpx.HTTPError as e:
            log.warning("no estimate from the catalog: %s", type(e).__name__)
            return None
        if r.status_code == 400:
            try:
                detail = r.json().get("detail", "the catalog refused the request")
            except ValueError:
                detail = "the catalog refused the request"
            raise HTTPException(400, detail)
        if r.status_code != 200:
            log.warning("no estimate from the catalog: HTTP %s", r.status_code)
            return None
        return r.json()

    async def report(self, rows: list[dict[str, Any]]) -> bool:
        if not self.s.catalog_key or not rows:
            return False
        try:
            r = await self.client.post(f"{self.s.catalog_url}/v1/runs", json=rows, headers=self._headers(), timeout=15)
            return r.status_code == 200
        except httpx.HTTPError:
            return False


def apply_constraints(seats: list[dict[str, Any]], c: dict[str, Any]) -> dict[str, Any]:
    """The seats a brief may reach under a folder's constraints: the roles it allows, and, with
    zero-retention, only seats whose provider keeps nothing. The council enforces this."""
    allowed = [s["role"] for s in seats if c.get("roles") is None or s["role"] in c["roles"]]
    if c.get("zero_retention"):
        keeps = {s["role"]: s.get("keeps") for s in seats}
        allowed = [r for r in allowed if keeps.get(r) == "nothing"]
    return {**c, "seats": allowed, "limited": len(allowed) < len(seats)}


def chosen_roster(seats: list[dict[str, Any]], c: dict[str, Any], choice: Any) -> list[dict[str, Any]]:
    """The seats a person picked ({role, model} each, Phase 7.1): each role once, every role allowed
    by the folder's rules. Models are checked by the catalog (known, and what their provider keeps)."""
    if not isinstance(choice, list) or not choice or len(choice) > len(seats):
        raise HTTPException(400, "seats: a list of {role, model}, at least one")
    by_role = {x["role"]: x for x in seats}
    out, seen = [], set()
    for ch in choice:
        if not isinstance(ch, dict) or not isinstance(ch.get("role"), str) or not isinstance(ch.get("model"), str):
            raise HTTPException(400, "seats: a list of {role, model}")
        role, model = ch["role"], ch["model"].strip()[:120]
        if role not in by_role:
            raise HTTPException(400, f"no such seat: {role[:40]}")
        if role in seen:
            raise HTTPException(400, f"seat {role} is listed twice")
        if c.get("roles") is not None and role not in c["roles"]:
            raise HTTPException(403, f"the {role} seat is not allowed in {c.get('path') or 'that folder'}")
        seen.add(role)
        out.append({**by_role[role], "model": model or by_role[role]["model"]})
    return out


SCENARIOS = ("one", "draft", "focused", "full")
# the seats of the scenarios that are not a council: their name and the council.yaml prompt they use
SOLO = {"one": [("Answers", "answer")], "draft": [("Drafts", "draft"), ("Checks", "check")]}


def scenario_roster(cfg: dict[str, Any], c: dict[str, Any], scenario: str, choice: Any) -> list[dict[str, Any]]:
    """The seats of a scenario (Phase 7.1). One model and Draft and check have their own seats
    (Answers; Drafts, then Checks), not council roles, so a folder's roles do not limit them; its
    zero-retention rule does, through the catalog. A focused council is the seats picked; a full
    council is every seat the folder allows."""
    seats = cfg["seats"]
    if scenario in SOLO:
        if not (cfg.get("scenarios") or {}).get("answer"):
            raise HTTPException(400, "this council has no scenarios set up (council.yaml: scenarios)")
        red = next((x for x in seats if x["role"] == "Red team"), seats[min(1, len(seats) - 1)])
        defaults = {"Answers": (seats[0]["model"], seats[0].get("color")), "Drafts": (seats[0]["model"], seats[0].get("color")),
                    "Checks": (red["model"], red.get("color"))}
        picked: dict[str, str] = {}
        if choice is not None:
            if not isinstance(choice, list) or not all(isinstance(x, dict) for x in choice):
                raise HTTPException(400, "seats: a list of {role, model}")
            picked = {str(x.get("role")): str(x.get("model") or "").strip()[:120] for x in choice}
            want = {r for r, _ in SOLO[scenario]}
            if set(picked) != want:
                raise HTTPException(400, f"seats: {' and '.join(sorted(want))} for this scenario")
        return [{"role": role, "model": picked.get(role) or defaults[role][0], "color": defaults[role][1],
                 "solo": key, "prompt": cfg["scenarios"][key]["prompt"]} for role, key in SOLO[scenario]]
    allowed = [x["role"] for x in seats if c.get("roles") is None or x["role"] in c["roles"]]
    if choice is None:
        rules = apply_constraints(seats, c)
        return [x for x in seats if x["role"] in rules["seats"]]
    roster = chosen_roster(seats, c, choice)
    if scenario == "full":
        missing = [r for r in allowed if r not in {x["role"] for x in roster}]
        if missing:
            raise HTTPException(400, "the full council has every seat the folder allows; missing: " + ", ".join(missing))
    return roster


def roster_body(roster: list[dict[str, Any]], clerk_model: str, brief_chars: int, cfg: dict[str, Any],
                zero: bool, max_tokens: int | None = None, scenario: str | None = None) -> dict[str, Any]:
    """What the catalog needs to estimate a council."""
    return {"brief_chars": brief_chars, "zero_retention": zero, "scenario": scenario or "focused",
            "seats": [{"role": x["role"], "model": x["model"]} for x in roster],
            "clerk": {"model": clerk_model},
            "seat_max_tokens": min(max_tokens or cfg["limits"]["seatMaxTokens"], cfg["limits"]["seatMaxTokens"]),
            "clerk_max_tokens": min(max_tokens or cfg["limits"]["clerkMaxTokens"], cfg["limits"]["clerkMaxTokens"])}


class Council:
    def __init__(self, settings: Settings, records: Records, client: httpx.AsyncClient) -> None:
        self.s = settings
        self.records = records
        self.client = client
        self.slots = asyncio.Semaphore(settings.config["limits"]["concurrentRuns"])
        self.library = LibraryClient(settings, client)
        self.catalog = CatalogClient(settings, client)

    async def estimate(self, brief_chars: int, roles: list[str] | None, max_tokens: int | None = None,
                       zero_retention: bool = False) -> dict[str, Any] | None:
        """The catalog's estimate for the seats this council would convene."""
        cfg = self.s.config
        seats = [x for x in cfg["seats"] if roles is None or x["role"] in roles]
        return await self.catalog.estimate(roster_body(seats, cfg["clerk"]["model"], brief_chars, cfg,
                                                       zero_retention, max_tokens))

    async def vet(self, convo: list[dict[str, Any]], c: dict[str, Any], choice: Any,
                  clerk_choice: Any, scenario: str | None = None) -> tuple[list[dict[str, Any]], str, dict[str, Any] | None]:
        """The roster for a run from the front end: the seats and models picked (or the folder's
        default seats), the clerk's model, and the catalog's estimate. Refuses a model the catalog
        does not know (400), one whose provider keeps data in a zero-retention folder (403), and a
        run that does not fit the month's budget (402)."""
        cfg = self.s.config
        default_clerk = cfg["clerk"]["model"]
        clerk_model = default_clerk
        if isinstance(clerk_choice, dict) and isinstance(clerk_choice.get("model"), str) and clerk_choice["model"].strip():
            clerk_model = clerk_choice["model"].strip()[:120]
        if scenario is not None:
            roster = scenario_roster(cfg, c, scenario, choice)
        elif choice is None:
            rules = apply_constraints(cfg["seats"], c)
            roster = [x for x in cfg["seats"] if x["role"] in rules["seats"]]
        else:
            roster = chosen_roster(cfg["seats"], c, choice)
        if not roster:
            raise HTTPException(400, "no seat may answer in that folder; change its settings")
        zero = bool(c.get("zero_retention"))
        est = await self.catalog.estimate(roster_body(roster, clerk_model, sum(len(_text_of(m)) for m in convo), cfg,
                                                      zero, scenario=scenario))
        if est is None:
            # the catalog cannot be reached: only the configured seats and clerk, as the folder's rules allow
            defaults = {x["role"]: x for x in cfg["seats"]}
            if scenario in SOLO:
                raise HTTPException(503, "the models cannot be checked right now; try again in a minute")
            if clerk_model != default_clerk or any(x["model"] != defaults[x["role"]]["model"] for x in roster):
                raise HTTPException(503, "the models cannot be checked right now; use the default models or try again")
            if zero and any(x.get("keeps") != "nothing" for x in roster):
                raise HTTPException(403, "a seat whose provider keeps data is not allowed in a zero-retention folder")
            return roster, clerk_model, None
        if not est.get("allowed", True):
            raise HTTPException(403, f"{c.get('path') or 'This folder'} takes zero-retention seats only: "
                                "pick models whose provider keeps nothing")
        if not est.get("fits", True):
            b = est.get("budget") or {}
            raise HTTPException(402, "not enough budget left this month: this run would cost about "
                                f"${est['about_usd']:.3f} and ${b.get('left_usd', 0):.2f} of ${b.get('limit_usd', 0):.0f} is left")
        keeps = {x["role"]: x.get("keeps") for x in est.get("seats") or []}
        roster = [{**x, "keeps": keeps.get(x["role"], x.get("keeps"))} for x in roster]
        return roster, clerk_model, est

    async def check_budget(self, convo: list[dict[str, Any]], roles: list[str] | None, max_tokens: int | None) -> None:
        """Refuses a run whose typical cost is more than is left of the month's budget (the
        catalog's rule). If the catalog cannot be reached the run goes ahead: the gateway's monthly
        limit still stops spending."""
        e = await self.estimate(sum(len(_text_of(m)) for m in convo), roles, max_tokens)
        if e is not None and not e.get("fits", True):
            b = e.get("budget") or {}
            raise HTTPException(402, "not enough budget left this month: this run would cost about "
                                f"${e['about_usd']:.3f} and ${b.get('left_usd', 0):.2f} of ${b.get('limit_usd', 0):.0f} is left")

    def check_brief(self, convo: list[dict[str, Any]]) -> None:
        if not any(m.get("role") == "user" and _text_of(m).strip() for m in convo):
            raise HTTPException(400, "no user message in the request")
        size = sum(len(_text_of(m)) for m in convo)
        if size > self.s.config["limits"]["maxBriefChars"]:
            raise HTTPException(413, f"brief too long ({size} characters; limit {self.s.config['limits']['maxBriefChars']})")

    async def run(self, convo: list[dict[str, Any]], user: str | None, max_tokens: int | None,
                  rules: dict[str, Any] | None = None, tags: list[str] | None = None,
                  roster: list[dict[str, Any]] | None = None,
                  clerk_model: str | None = None, scenario: str | None = None) -> AsyncIterator[tuple[str, Any]]:
        """Yields ("intro", text), ("seat", result), ("clerk", result), ("done", run) and ("wait", None)
        while nothing has arrived for a while (so streaming can send keepalives).

        Scenarios (Phase 7.1): one (a single seat), draft (Drafts, then Checks reads the draft),
        focused (the seats at once), full (the seats at once, then round 2: each seat challenges one
        claim; its results come as ("seat", result) with round 2). None is the whole council."""
        cfg = self.s.config
        seat_tokens = min(max_tokens or cfg["limits"]["seatMaxTokens"], cfg["limits"]["seatMaxTokens"])
        clerk_tokens = min(max_tokens or cfg["limits"]["clerkMaxTokens"], cfg["limits"]["clerkMaxTokens"])
        run_id = str(uuid.uuid4())
        started = time.monotonic()
        if roster is not None:
            seats = roster
        else:
            seats = cfg["seats"] if rules is None else [s for s in cfg["seats"] if s["role"] in rules["seats"]]
        clerk_model = clerk_model or cfg["clerk"]["model"]
        if not seats:
            raise HTTPException(400, "no seat may answer in that folder")
        rounds = 2 if scenario == "full" else 1
        yield "start", {"id": run_id, "rules": rules, "scenario": scenario, "rounds": rounds,
                        "seats": [{"seat": i + 1, "role": s["role"], "model": s["model"], "color": s.get("color", "#8B9BB4"),
                                   "keeps": s.get("keeps"), "after": "Drafts" if s["role"] == "Checks" else None}
                                  for i, s in enumerate(seats)]}
        yield "intro", f"**Council in session:** {len(seats)} seats are answering; the clerk sums up at the end.\n\n"

        def messages_for(seat: dict[str, Any], extra: str = "") -> list[dict[str, Any]]:
            if seat.get("solo"):
                return solo_messages(cfg, seat["prompt"], convo, extra)
            return seat_messages(cfg, seat, convo, len(seats))

        async def one(i: int, seat: dict[str, Any], msgs: list[dict[str, Any]], rnd: int = 1) -> tuple[int, dict[str, Any]]:
            res = await call_model(self.client, self.s, seat["model"], msgs, seat_tokens, user)
            res.update({"seat": i + 1, "role": seat["role"], "model": seat["model"]})
            if rnd > 1:
                res["round"] = rnd
            return i, res

        async def gather(jobs: list[Any], out: list[Any]) -> AsyncIterator[tuple[str, Any]]:
            tasks = {asyncio.create_task(j) for j in jobs}
            try:
                while tasks:
                    done, tasks = await asyncio.wait(tasks, timeout=KEEPALIVE_SECONDS, return_when=asyncio.FIRST_COMPLETED)
                    if not done:
                        yield "wait", None
                    for t in done:
                        i, res = t.result()
                        out[i] = res
                        yield "seat", res
            finally:
                for t in tasks:
                    t.cancel()

        results: list[dict[str, Any] | None] = [None] * len(seats)
        if scenario == "draft":
            # the draft first; the check reads it
            async for ev in gather([one(0, seats[0], messages_for(seats[0]))], results):
                yield ev
            draft = results[0]
            draft_text = draft["text"] if draft and draft["ok"] else "(the draft could not be written)"
            async for ev in gather([one(1, seats[1], messages_for(seats[1], "The draft answer to check:\n\n" + draft_text))], results):
                yield ev
        else:
            async for ev in gather([one(i, seat, messages_for(seat)) for i, seat in enumerate(seats)], results):
                yield ev
        final = [r for r in results if r is not None]

        round2: list[dict[str, Any]] = []
        if scenario == "full" and sum(1 for r in final if r["ok"]) >= 2:
            yield "round", {"round": 2, "title": "Cross-examination", "detail": "each seat challenges one claim"}
            answered = [(i, seat) for i, seat in enumerate(seats) if results[i] and results[i]["ok"]]
            out2: list[dict[str, Any] | None] = [None] * len(seats)
            async for ev in gather([one(i, seat, cross_messages(cfg, seat, convo, final), 2) for i, seat in answered], out2):
                yield ev
            round2 = [r for r in out2 if r is not None]

        if any(r["ok"] for r in final):
            clerk_task = asyncio.create_task(call_model(self.client, self.s, clerk_model,
                                                        clerk_messages(cfg, convo, final, round2), clerk_tokens, user))
            while True:
                done, _ = await asyncio.wait({clerk_task}, timeout=KEEPALIVE_SECONDS)
                if done:
                    break
                yield "wait", None
            clerk = clerk_task.result()
        else:
            clerk = {"ok": False, "error": "no seat answered", "cost_usd": 0.0}
        clerk["model"] = clerk_model
        yield "clerk", clerk

        # The record's data (verdict, stances, claims, steps, open questions), from the clerk.
        structure = None
        if clerk.get("ok"):
            roles = [r["role"] for r in final]
            msgs = structure_messages(convo, final, clerk["text"], round2)
            for attempt in (1, 2):
                st_task = asyncio.create_task(call_model(self.client, self.s, clerk_model, msgs,
                                                         cfg["limits"]["clerkMaxTokens"], user,
                                                         {"response_format": {"type": "json_object"}}))
                while True:
                    done, _ = await asyncio.wait({st_task}, timeout=KEEPALIVE_SECONDS)
                    if done:
                        break
                    yield "wait", None
                st = st_task.result()
                clerk["cost_usd"] = float(clerk.get("cost_usd") or 0) + float(st.get("cost_usd") or 0)
                if st.get("ok"):
                    structure, why = structure_from(st["text"], roles)
                else:
                    why = f"the call failed: {st.get('error')}"
                if structure is not None:
                    break
                # Counts only in the log: never the brief or an answer.
                log.warning("run %s: the record's structure could not be read (attempt %d): %s; "
                            "finish_reason=%s, output_tokens=%s, chars=%d", run_id, attempt, why,
                            st.get("finish_reason"), st.get("output_tokens"), len(st.get("text") or ""))
                if st.get("ok"):
                    msgs = msgs + [{"role": "assistant", "content": st["text"]},
                                   {"role": "user", "content": "That was not one JSON object with a verdict. "
                                    "Reply again with only the JSON object, in the shape given, and nothing else."}]
        clerk["structure"] = structure
        yield "structure", structure

        cost = (sum(float(r.get("cost_usd") or 0) for r in final + round2) + float(clerk.get("cost_usd") or 0))
        for r in final + round2:
            seat = next((s for s in seats if s["role"] == r["role"]), {})
            r["color"], r["keeps"] = seat.get("color"), seat.get("keeps")
        answered = sum(1 for r in final if r["ok"])
        run = {
            "id": run_id, "user": user, "service": VERSION,
            "status": "complete" if answered == len(seats) and clerk["ok"] else ("partial" if answered else "failed"),
            "brief": [{"role": m["role"], "content": _text_of(m)} for m in convo],
            "seats": final, "clerk": clerk, "cost_usd": round(cost, 6),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "rules": rules, "tags": tags or [], "scenario": scenario,
            "rounds": [{"round": 2, "answers": round2}] if round2 else [],
        }
        try:
            await self.records.save(run)
            run["stored"] = True
        except Exception as e:  # the answer still reaches the person; the footer says it was not stored
            log.error("run %s: decision record not stored: %s", run_id, type(e).__name__)
            run["stored"] = False
        if run["stored"]:
            # tell the library where the record sits; if it cannot be reached, the reconciler retries
            placed = await self.library.place([{
                "run_id": run_id, "owner": user, "folder_id": (rules or {}).get("folder_id"), "tags": tags or [],
                "created_at": datetime.now(timezone.utc).isoformat(), "cost_usd": run["cost_usd"],
                "verdict": (structure or {}).get("verdict")}])
            if placed:
                try:
                    await self.records.mark_placed(run_id)
                except Exception as e:
                    log.warning("run %s: placed in the library, not marked here: %s", run_id, type(e).__name__)
        if run["stored"]:
            # tell the catalog the cost and answer counts; if it cannot be reached, the reconciler retries
            if await self.catalog.report([catalog_report(run_id, user, datetime.now(timezone.utc).isoformat(),
                                                         run["cost_usd"], final + round2, clerk)]):
                try:
                    await self.records.mark_reported([run_id])
                except Exception as e:
                    log.warning("run %s: reported to the catalog, not marked here: %s", run_id, type(e).__name__)
        log.info("run %s: %s, %d/%d seats, clerk %s, $%.4f, %.1fs", run_id, run["status"], answered, len(seats),
                 "ok" if clerk["ok"] else "failed", cost, run["duration_ms"] / 1000)
        yield "done", run


async def reconcile(council: "Council", records: Records, every: float = 300) -> None:
    """Tells the library about records it missed and the catalog about runs it missed (each was
    down when they were kept), every 5 minutes. Until then those records are not listed anywhere,
    which is the safe side."""
    while True:
        if council.s.library_key:
            try:
                rows = await records.unplaced()
                if rows and await council.library.place(rows):
                    for r in rows:
                        await records.mark_placed(r["run_id"])
                    log.info("reconciled %d record(s) with the library", len(rows))
            except asyncio.CancelledError:
                raise
            except Exception as e:  # try again next time
                log.warning("reconcile with the library failed: %s", type(e).__name__)
        if council.s.catalog_key:
            try:
                rows = await records.unreported()
                if rows and await council.catalog.report(rows):
                    await records.mark_reported([r["run_id"] for r in rows])
                    log.info("reported %d run(s) to the catalog", len(rows))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log.warning("reporting to the catalog failed: %s", type(e).__name__)
        await asyncio.sleep(every)


# ------------------------------------------------------------------ HTTP API (OpenAI-compatible)

def create_app(settings: Settings | None = None, records: Records | None = None,
               transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = settings or Settings()
        state["settings"] = s
        state["records"] = records or Records(s.database_url)
        state["client"] = httpx.AsyncClient(transport=transport) if transport else httpx.AsyncClient()
        state["council"] = Council(s, state["records"], state["client"])
        log.info("council %s ready: %d seats, clerk %s", VERSION, len(s.config["seats"]), s.config["clerk"]["model"])
        task = (asyncio.create_task(reconcile(state["council"], state["records"]))
                if s.library_key or s.catalog_key else None)
        yield
        if task:
            task.cancel()
        await state["client"].aclose()

    app = FastAPI(title="Polyclave council", version=VERSION, lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)

    def authorize(request: Request) -> None:
        got = request.headers.get("authorization", "")
        want = f"Bearer {state['settings'].api_key}"
        if not hmac.compare_digest(got.encode(), want.encode()):
            raise HTTPException(401, "invalid or missing key")

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        try:
            await state["records"].ensure_schema()
            await state["records"].ping()
        except Exception as e:
            return JSONResponse({"status": "database unavailable", "error": type(e).__name__}, status_code=503)
        return {"status": "ok", "version": VERSION}

    @app.get("/v1/models")
    async def models(request: Request):
        authorize(request)
        now = int(time.time())
        return {"object": "list", "data": [
            {"id": "council", "object": "model", "created": now, "owned_by": "polyclave"},
            {"id": "clerk", "object": "model", "created": now, "owned_by": "polyclave"}]}

    # ---- records for the front end. Which records a person may see is the library's answer
    # (ADR 0022); callers holding this key are trusted to have asked it.

    def seats_cfg() -> list[dict[str, Any]]:
        return state["settings"].config["seats"]

    async def json_body(request: Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be a JSON object")
        return body

    @app.exception_handler(LibraryRefused)
    async def library_refused(request: Request, exc: LibraryRefused):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status)

    @app.get("/v1/seats")
    async def seats(request: Request):
        """The seats and the clerk, so a page can show which seats a folder's rules leave in."""
        authorize(request)
        cfg = state["settings"].config
        return {"seats": [{"role": x["role"], "model": x["model"], "color": x.get("color"), "keeps": x.get("keeps"),
                           "job": x.get("job")} for x in cfg["seats"]],
                "clerk": {"model": cfg["clerk"]["model"]},
                # the answer limits, for estimates ("at most")
                "limits": {"seat_max_tokens": cfg["limits"]["seatMaxTokens"],
                           "clerk_max_tokens": cfg["limits"]["clerkMaxTokens"]}}

    @app.post("/v1/estimate")
    async def estimate_run(request: Request):
        """Before convening: the price, time and budget for the seats a brief in this folder would
        reach (the library's rules, the catalog's prices). {brief_chars, folder_id, user}"""
        authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be a JSON object")
        council: Council = state["council"]
        user = body.get("user") if isinstance(body.get("user"), str) else None
        folder = body.get("folder_id") or None
        if folder is not None:
            try:
                folder = str(uuid.UUID(str(folder)))
            except ValueError:
                raise HTTPException(404, "no such folder")
        c = await council.library.rules(user, folder)
        rules = apply_constraints(seats_cfg(), c)
        cfg = state["settings"].config
        try:
            chars = max(0, min(int(body.get("brief_chars") or 0), cfg["limits"]["maxBriefChars"]))
        except (TypeError, ValueError):
            raise HTTPException(400, "brief_chars is a number")
        zero = bool(rules.get("zero_retention"))
        scenario = body.get("scenario")
        if scenario is not None and scenario not in SCENARIOS:
            raise HTTPException(400, "scenario: one, draft, focused or full")
        if body.get("seats") is None and scenario is None:
            e = await council.estimate(chars, rules["seats"], None, zero)
        else:
            # the seats and models picked on the brief page; not refused here for a model that keeps
            # data or for the budget: the estimate says so (allowed, fits) and the page shows why
            roster = (scenario_roster(cfg, c, scenario, body.get("seats")) if scenario
                      else chosen_roster(cfg["seats"], c, body.get("seats")))
            clerk = body.get("clerk") if isinstance(body.get("clerk"), dict) else {}
            clerk_model = str(clerk.get("model") or cfg["clerk"]["model"])[:120]
            e = await council.catalog.estimate(roster_body(roster, clerk_model, chars, cfg, zero, scenario=scenario))
        if e is None:
            raise HTTPException(503, "no estimate right now: the catalog did not answer")
        return {**e, "folder": {"path": c.get("path"), "roles": c.get("roles"), "zero_retention": zero}}

    @app.get("/v1/runs")
    async def list_runs(request: Request, limit: int = 20):
        """The latest records, for the operator scripts (84, 85, 86): counts, costs and times, no text."""
        authorize(request)
        return {"runs": await state["records"].list(max(1, min(limit, 100)))}

    @app.post("/v1/runs/select")
    async def select_runs(request: Request):
        """Summaries of the given records (the library's selection), newest first, searchable."""
        authorize(request)
        body = await json_body(request)
        ids = body.get("ids") or []
        if not isinstance(ids, list) or len(ids) > 20000:
            raise HTTPException(400, "ids: a list of record ids")
        try:
            ids = [str(uuid.UUID(str(i))) for i in ids]
        except ValueError:
            raise HTTPException(400, "ids: not record ids")
        q = str(body.get("q") or "").strip()[:200] or None
        limit = max(1, min(int(body.get("limit") or 30), 100))
        offset = max(0, int(body.get("offset") or 0))
        runs, more = await state["records"].select(ids, q, limit, offset)
        return {"runs": runs, "more": more}

    @app.get("/v1/runs/{run_id}")
    async def get_run(request: Request, run_id: str):
        authorize(request)
        try:
            uuid.UUID(run_id)
        except ValueError:
            raise HTTPException(404, "no such run")
        run = await state["records"].get(run_id)
        if not run:
            raise HTTPException(404, "no such run")
        return run

    CALLS = ("accepted", "rejected", "edited", "open")

    async def own_record(run_id: str, user: Any) -> dict[str, Any]:
        """A record whose points this person may call: only the person who convened it. (Who may
        see a record is the library's answer; the front end asks it first.)"""
        try:
            rid = str(uuid.UUID(run_id))
        except ValueError:
            raise HTTPException(404, "no such record")
        rec = await state["records"].get(rid)
        if not rec:
            raise HTTPException(404, "no such record")
        if not isinstance(user, str) or rec.get("user") != user:
            raise HTTPException(403, "only the person who convened the council makes the calls on its points")
        return rec

    def points_of(rec: dict[str, Any]) -> list[dict[str, Any]]:
        return ((rec.get("clerk") or {}).get("structure") or {}).get("points") or []

    @app.put("/v1/runs/{run_id}/calls/{n}")
    async def make_call(request: Request, run_id: str, n: int):
        """The person's call on one point: accepted, rejected, edited (with their wording) or open."""
        authorize(request)
        body = await json_body(request)
        rec = await own_record(run_id, body.get("user"))
        if not 0 <= n < len(points_of(rec)):
            raise HTTPException(404, "no such point")
        state_ = body.get("state")
        if state_ not in CALLS:
            raise HTTPException(400, "state: accepted, rejected, edited or open")
        wording = str(body.get("wording") or "").strip()[:400]
        if state_ == "edited" and not wording:
            raise HTTPException(400, "an edited point needs your wording")
        call = None if state_ == "open" else {"state": state_, "wording": wording if state_ == "edited" else "",
                                              "at": datetime.now(timezone.utc).isoformat()}
        return {"calls": await state["records"].set_call(rec["id"], n, call)}

    @app.post("/v1/runs/{run_id}/final")
    async def write_final(request: Request, run_id: str):
        """The final decision: the accepted and edited points, in the person's words, and what was
        rejected. Written from the calls, without a model; the council's answers stay as they were."""
        authorize(request)
        body = await json_body(request)
        rec = await own_record(run_id, body.get("user"))
        points, calls = points_of(rec), rec.get("calls") or {}
        if not points:
            raise HTTPException(409, "this record has no points to decide on")
        open_ = [i + 1 for i in range(len(points)) if str(i) not in calls]
        if open_:
            raise HTTPException(409, "make a call on every point first; open: " + ", ".join(map(str, open_)))
        keep = [(calls[str(i)].get("wording") if calls[str(i)]["state"] == "edited" else p["text"])
                for i, p in enumerate(points) if calls[str(i)]["state"] in ("accepted", "edited")]
        dropped = [p["text"] for i, p in enumerate(points) if calls[str(i)]["state"] == "rejected"]
        verdict = ((rec.get("clerk") or {}).get("structure") or {}).get("verdict") or ""
        lines = ["Decision" + (f" on: {verdict}" if verdict else ""), ""]
        lines += [f"{k + 1}. {t}" for k, t in enumerate(keep)] or ["(no point was kept)"]
        if dropped:
            lines += ["", "Not adopted:"] + [f"- {t}" for t in dropped]
        final = {"text": "\n".join(lines), "kept": keep, "rejected": dropped, "by": rec["user"],
                 "at": datetime.now(timezone.utc).isoformat()}
        await state["records"].set_final(rec["id"], final)
        return final

    @app.post("/v1/runs")
    async def new_run(request: Request):
        """A council run as a stream of JSON events, for the council front end: start, seat (one per
        seat as it answers), clerk, structure, done; comments keep the connection open meanwhile."""
        authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")
        convo = body.get("messages") or []
        user = body.get("user") if isinstance(body.get("user"), str) else None
        council: Council = state["council"]
        council.check_brief(convo)
        folder = body.get("folder_id") or None
        if folder is not None:
            try:
                folder = str(uuid.UUID(str(folder)))
            except ValueError:
                raise HTTPException(404, "no such folder")
        # the folder's rules (from the library) decide which seats may read this brief; the person
        # may pick the seats and models within them (the catalog checks each model and the budget);
        # the record keeps a copy of the rules and the models
        scenario = body.get("scenario")
        if scenario is not None and scenario not in SCENARIOS:
            raise HTTPException(400, "scenario: one, draft, focused or full")
        c = await council.library.rules(user, folder)
        roster, clerk_model, est = await council.vet(convo, c, body.get("seats"), body.get("clerk"), scenario)
        rules = {**apply_constraints(seats_cfg(), c), "seats": [x["role"] for x in roster],
                 "models": {x["role"]: x["model"] for x in roster}, "clerk_model": clerk_model,
                 "chosen": body.get("seats") is not None, "scenario": scenario,
                 # what the catalog expected, shown on the record next to what it cost and took
                 "estimate": {"about_usd": est["about_usd"], "seconds": est["seconds"]} if est else None}
        tags = [str(t)[:32] for t in (body.get("tags") or []) if isinstance(t, str) and t.strip()][:12]
        if council.slots.locked():
            raise HTTPException(429, "the council is busy with other runs; try again in a minute")

        async def events() -> AsyncIterator[bytes]:
            async with council.slots:
                async for kind, val in council.run(convo, user, None, rules, tags, roster, clerk_model, scenario):
                    if kind == "wait":
                        yield b": keepalive\n\n"
                    elif kind == "intro":
                        continue
                    elif kind == "done":
                        out = {k: val[k] for k in ("id", "status", "stored", "cost_usd", "duration_ms")}
                        yield f"event: done\ndata: {json.dumps(out)}\n\n".encode()
                    else:
                        yield f"event: {kind}\ndata: {json.dumps(val, ensure_ascii=False)}\n\n".encode()

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.post("/v1/chat/completions")
    async def chat(request: Request):
        authorize(request)
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")
        model = body.get("model") or "council"
        convo = body.get("messages") or []
        stream = bool(body.get("stream"))
        user = body.get("user") if isinstance(body.get("user"), str) else None
        max_tokens = body.get("max_tokens") or body.get("max_completion_tokens")
        max_tokens = int(max_tokens) if isinstance(max_tokens, (int, float)) and max_tokens > 0 else None
        s: Settings = state["settings"]
        completion_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())

        if model == "clerk":  # short helper calls such as conversation titles: one call to the clerk
            res = await call_model(state["client"], s, s.config["clerk"]["model"],
                                   [{"role": m.get("role", "user"), "content": _text_of(m)} for m in convo],
                                   min(max_tokens or 200, s.config["limits"]["clerkMaxTokens"]), user)
            if not res["ok"]:
                raise HTTPException(502, f"clerk: {res['error']}")
            return reply(completion_id, created, "clerk", res["text"], stream)
        if model != "council":
            raise HTTPException(404, f"unknown model {model!r}; this service offers council and clerk")

        council: Council = state["council"]
        council.check_brief(convo)
        await council.check_budget(convo, None, max_tokens)
        if council.slots.locked():
            raise HTTPException(429, "the council is busy with other runs; try again in a minute")

        if not stream:
            async with council.slots:
                parts: list[str] = []
                seats_text: list[str] = []
                clerk_text = ""
                run: dict[str, Any] = {}
                async for kind, val in council.run(convo, user, max_tokens):
                    if kind == "seat":
                        seats_text.append(seat_section(val))
                    elif kind == "clerk":
                        clerk_text = val["text"] if val["ok"] else f"_The clerk could not sum up: {val['error']}_"
                    elif kind == "done":
                        run = val
                parts = ["## The seats\n\n", *seats_text, "## The clerk's summary\n\n", clerk_text,
                         run_footer(run["id"], run["seats"], run["cost_usd"], run["stored"])]
                resp = reply(completion_id, created, "council", "".join(parts), False)
                resp["council_run"] = {"id": run["id"], "status": run["status"], "stored": run["stored"],
                                       "cost_usd": run["cost_usd"]}
                return resp

        async def events() -> AsyncIterator[bytes]:
            async with council.slots:
                yield sse(chunk(completion_id, created, "council", {"role": "assistant", "content": ""}))
                first_seat = True
                async for kind, val in council.run(convo, user, max_tokens):
                    if kind == "wait":
                        yield b": keepalive\n\n"
                        continue
                    if kind in ("start", "structure"):
                        continue
                    if kind == "intro":
                        text = val
                    elif kind == "seat":
                        text = ("## The seats\n\n" if first_seat else "") + seat_section(val)
                        first_seat = False
                    elif kind == "clerk":
                        text = "## The clerk's summary\n\n" + (
                            val["text"] if val["ok"] else f"_The clerk could not sum up: {val['error']}_")
                    else:  # done
                        text = run_footer(val["id"], val["seats"], val["cost_usd"], val["stored"])
                    yield sse(chunk(completion_id, created, "council", {"content": text}))
                yield sse(chunk(completion_id, created, "council", {}, finish="stop"))
                yield b"data: [DONE]\n\n"

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app


def chunk(cid: str, created: int, model: str, delta: dict[str, Any], finish: str | None = None) -> dict[str, Any]:
    return {"id": cid, "object": "chat.completion.chunk", "created": created, "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def sse(obj: dict[str, Any]) -> bytes:
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode()


def reply(cid: str, created: int, model: str, text: str, stream: bool):
    if stream:
        async def one() -> AsyncIterator[bytes]:
            yield sse(chunk(cid, created, model, {"role": "assistant", "content": text}))
            yield sse(chunk(cid, created, model, {}, finish="stop"))
            yield b"data: [DONE]\n\n"
        return StreamingResponse(one(), media_type="text/event-stream")
    return {"id": cid, "object": "chat.completion", "created": created, "model": model,
            "choices": [{"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}


app = create_app()
