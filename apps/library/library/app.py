"""Polyclave library service: folders, their rules, where each decision record sits (its folder,
tags and archive state), and saved briefs. Phase 7.1 step 1, ADR 0022: the library owns this
business logic and its own database; the council service owns the runs and the records' content.
Phase 7.2 adds each person's look: density and theme.

Internal only. Callers hold LIBRARY_API_KEY (the council front end and the council service) and
say who the person is with ?user= (web:<username>, set from the signed-in session, never by the
browser). Rules are in rules.py.
"""

from __future__ import annotations

import hmac
import logging
import os
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from .rules import (DEFAULT_PREFERENCES, FOLDER_COLORS, MAX_COUNCILS, MAX_DEPTH, Refused, can_file, can_see, chain, clean_council,
                    clean_preferences, clean_tags, confidential_owner, constraints, everyone_sees, folder_settings, ids_of, is_archived, merge_tags)

log = logging.getLogger("library")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
VERSION = os.environ.get("LIBRARY_VERSION", "dev")
MAX_DRAFT = 60000

SCHEMA = """
CREATE TABLE IF NOT EXISTS folders (
  id              uuid PRIMARY KEY,
  parent_id       uuid REFERENCES folders(id),
  name            text NOT NULL,
  owner           text NOT NULL,
  visibility      text NOT NULL CHECK (visibility IN ('private', 'shared')),
  seats           text[],
  zero_retention  boolean NOT NULL DEFAULT false,
  confidential    boolean NOT NULL DEFAULT false,
  color           text NOT NULL DEFAULT 'cobalt',
  archived_at     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS folders_parent ON folders (parent_id);
-- Where each decision record sits. The run itself is in the council service; created_at, cost_usd
-- and verdict are a copy it sends once, for the folder pages' counts and latest verdict.
CREATE TABLE IF NOT EXISTS placements (
  run_id       uuid PRIMARY KEY,
  owner        text,
  folder_id    uuid REFERENCES folders(id),
  tags         text[] NOT NULL DEFAULT '{}',
  archived_at  timestamptz,
  created_at   timestamptz NOT NULL,
  cost_usd     numeric(12, 6) NOT NULL DEFAULT 0,
  verdict      text
);
CREATE INDEX IF NOT EXISTS placements_folder ON placements (folder_id);
CREATE INDEX IF NOT EXISTS placements_tags ON placements USING gin (tags);
CREATE TABLE IF NOT EXISTS drafts (
  id          uuid PRIMARY KEY,
  owner       text NOT NULL,
  folder_id   uuid REFERENCES folders(id),
  brief       text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS drafts_owner ON drafts (owner, folder_id);
-- saved councils (Phase 7.1): a scenario, seats and models under a name; one may be the default
CREATE TABLE IF NOT EXISTS councils (
  id           uuid PRIMARY KEY,
  owner        text NOT NULL,
  name         text NOT NULL,
  scenario     text NOT NULL,
  seats        jsonb NOT NULL,
  clerk_model  text,
  is_default   boolean NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (owner, name)
);
CREATE UNIQUE INDEX IF NOT EXISTS councils_one_default ON councils (owner) WHERE is_default;
-- each person's look (Phase 7.2): compact or comfortable, light, dark or system
CREATE TABLE IF NOT EXISTS preferences (
  owner       text PRIMARY KEY,
  density     text NOT NULL DEFAULT 'compact' CHECK (density IN ('compact', 'comfortable')),
  theme       text NOT NULL DEFAULT 'light' CHECK (theme IN ('light', 'dark', 'system')),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
"""


class Settings:
    def __init__(self) -> None:
        self.api_key = os.environ.get("LIBRARY_API_KEY", "")
        self.database_url = os.environ.get("DATABASE_URL", "")
        if not self.api_key:
            raise RuntimeError("LIBRARY_API_KEY is not set")


def _uuid(value: Any, what: str = "folder") -> str:
    try:
        return str(uuid.UUID(str(value)))
    except ValueError:
        raise Refused(404, f"no such {what}")


class Store:
    """The library's tables in PostgreSQL."""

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

    async def folders(self) -> dict[str, dict[str, Any]]:
        async with await self.conn() as c:
            cur = await c.execute("SELECT id, parent_id, name, owner, visibility, seats, zero_retention, confidential,"
                                  " archived_at, color FROM folders")
            rows = await cur.fetchall()
        return {str(r[0]): {"id": str(r[0]), "parent_id": str(r[1]) if r[1] else None, "name": r[2], "owner": r[3],
                            "visibility": r[4], "seats": list(r[5]) if r[5] is not None else None,
                            "zero_retention": r[6], "confidential": r[7],
                            "archived_at": r[8].isoformat() if r[8] else None, "color": r[9]} for r in rows}

    async def placements(self) -> list[dict[str, Any]]:
        async with await self.conn() as c:
            cur = await c.execute("SELECT run_id, owner, folder_id, tags, archived_at, created_at, cost_usd, verdict"
                                  " FROM placements")
            rows = await cur.fetchall()
        return [{"run_id": str(r[0]), "owner": r[1], "folder_id": str(r[2]) if r[2] else None, "tags": list(r[3] or []),
                 "archived": r[4] is not None, "created_at": r[5], "cost_usd": float(r[6]), "verdict": r[7]} for r in rows]


class Library:
    def __init__(self, store: Store) -> None:
        self.store = store

    # ---- who sees which placement

    @staticmethod
    def _views(folders: dict[str, dict[str, Any]], user: str | None):
        visible, live = set(), set()
        chains = {}
        for fid in folders:
            ch = chain(folders, fid)
            chains[fid] = ch
            if can_see(ch, user):
                visible.add(fid)
                if not is_archived(ch):
                    live.add(fid)
        return visible, live, chains

    async def overview(self, user: str | None) -> dict[str, Any]:
        folders = await self.store.folders()
        places = await self.store.placements()
        visible, live, chains = self._views(folders, user)
        month_start = datetime.now(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        count = {fid: 0 for fid in visible}
        stats = {fid: {"runs": 0, "cost": 0.0, "latest": None} for fid in visible}
        unfiled = archived_runs = 0
        un = {"runs": 0, "cost": 0.0, "latest": None}
        tags: dict[str, int] = {}

        def add(st: dict[str, Any], p: dict[str, Any]) -> None:
            if p["created_at"] >= month_start:
                st["runs"] += 1
                st["cost"] += p["cost_usd"]
            at = p["created_at"].isoformat()
            if st["latest"] is None or at > st["latest"]["at"]:
                st["latest"] = {"id": p["run_id"], "at": at, "verdict": p["verdict"]}

        for p in places:
            fid = p["folder_id"]
            if fid and fid not in visible:
                continue
            if p["archived"] or (fid and fid not in live):
                archived_runs += 1
                continue
            for t in p["tags"]:
                tags[t] = tags.get(t, 0) + 1
            if not fid:
                unfiled += 1
                add(un, p)
                continue
            count[fid] += 1
            for anc in ids_of(chains[fid]):
                add(stats[anc], p)
        total = {fid: 0 for fid in visible}
        for fid in visible:
            for anc in ids_of(chains[fid]):
                if anc in total and fid in live:
                    total[anc] += count[fid]
        out = []
        for fid in visible:
            ch = chains[fid]
            f = ch[-1]
            out.append({
                "id": fid, "parent_id": f["parent_id"], "name": f["name"], "owner": f["owner"], "mine": f["owner"] == user,
                "color": f["color"], "visibility": f["visibility"], "seats": f["seats"],
                "zero_retention": f["zero_retention"], "confidential": f["confidential"],
                "archived": bool(f["archived_at"]), "archived_above": is_archived(ch[:-1]),
                "depth": len(ch) - 1, "count": count[fid], "total": total[fid], "can_file": can_file(ch, user),
                "month_runs": stats[fid]["runs"], "month_cost": round(stats[fid]["cost"], 6), "latest": stats[fid]["latest"],
                "constraints": constraints(ch),
            })
        out.sort(key=lambda d: [x["name"].lower() for x in chains[d["id"]]])
        tops = [f for f in out if f["depth"] == 0 and f["id"] in live]
        return {
            "folders": out,
            "unfiled": unfiled,
            "all": unfiled + sum(count[fid] for fid in live),
            "archived": archived_runs + sum(1 for f in out if f["archived"] and not f["archived_above"]),
            "tags": [{"tag": t, "count": n} for t, n in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))],
            "month": {"runs": un["runs"] + sum(f["month_runs"] for f in tops),
                      "cost": round(un["cost"] + sum(f["month_cost"] for f in tops), 6)},
            "unfiled_latest": un["latest"],
            "colors": list(FOLDER_COLORS),
            # for the account menu: the records this person convened, and the folders they own
            "yours": {"records": sum(1 for p in places if user and p["owner"] == user),
                      "folders": sum(1 for f in out if f["mine"] and not f["archived"])},
        }

    async def selection(self, user: str | None, folder: str, tag: str | None) -> dict[str, Any]:
        """Which records a list shows, by id. A record the library has not been told about yet is
        not shown anywhere: safe by default (the council service files every record it keeps)."""
        folders = await self.store.folders()
        places = await self.store.placements()
        visible, live, chains = self._views(folders, user)
        if folder not in ("all", "unfiled", "archive"):
            folder = _uuid(folder)
            if folder not in visible:
                raise Refused(404, "no such folder")
        below = {fid for fid in live if folder in ids_of(chains[fid])} if folder not in ("all", "unfiled", "archive") else set()

        def shown(p: dict[str, Any]) -> bool:
            fid = p["folder_id"]
            if fid and fid not in visible:
                return False
            gone = p["archived"] or (fid is not None and fid not in live)
            if folder == "archive":
                return gone
            if gone:
                return False
            if folder == "all":
                return True
            if folder == "unfiled":
                return fid is None
            return fid in below

        return {"ids": [p["run_id"] for p in places if shown(p) and (not tag or tag in p["tags"])]}

    async def lookup(self, user: str | None, ids: list[str]) -> dict[str, Any]:
        folders = await self.store.folders()
        visible, live, chains = self._views(folders, user)
        wanted = set(ids)
        out = {}
        for p in await self.store.placements():
            if p["run_id"] not in wanted:
                continue
            fid = p["folder_id"]
            if fid and fid not in visible:
                continue
            ch = chains[fid] if fid else []
            out[p["run_id"]] = {"folder_id": fid, "path": constraints(ch)["path"], "color": ch[-1]["color"] if ch else None,
                                "tags": p["tags"], "archived": p["archived"] or (fid is not None and fid not in live),
                                "owner": p["owner"]}
        return {"placements": out}

    async def placement(self, user: str | None, rid: str) -> dict[str, Any]:
        rid = _uuid(rid, "record")
        got = (await self.lookup(user, [rid]))["placements"]
        if rid not in got:
            raise Refused(404, "no such record, or not filed yet")
        folders = await self.store.folders()
        p = got[rid]
        ch = chain(folders, p["folder_id"]) if p["folder_id"] else []
        owner = confidential_owner(ch)
        p["can_move"] = owner is None or owner == user
        return p

    async def rules_for(self, user: str | None, fid: str | None) -> dict[str, Any]:
        """The constraints for convening in a folder; refuses folders this person cannot use."""
        if not fid or fid == "unfiled":
            return constraints([])
        fid = _uuid(fid)
        folders = await self.store.folders()
        ch = chain(folders, fid)
        if not can_see(ch, user):
            raise Refused(404, "no such folder")
        if not can_file(ch, user):
            raise Refused(403, "you cannot convene the council in that folder")
        if is_archived(ch):
            raise Refused(400, "that folder is archived; restore it first")
        return constraints(ch)

    # ---- folders

    async def create_folder(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        folders = await self.store.folders()
        parent = body.get("parent_id") or None
        ch = chain(folders, _uuid(parent)) if parent else []
        if parent:
            parent = ch[-1]["id"]
            if not can_file(ch, user):
                raise Refused(403, "you cannot create folders there")
            if is_archived(ch):
                raise Refused(400, "that folder is archived; restore it first")
        if len(ch) >= MAX_DEPTH:
            raise Refused(400, f"folders nest at most {MAX_DEPTH} deep")
        st = folder_settings(body)
        if any(f["parent_id"] == parent and f["name"].lower() == st["name"].lower() and can_see(chain(folders, f["id"]), user)
               for f in folders.values()):
            raise Refused(409, "a folder with that name is already there")
        fid = str(uuid.uuid4())
        async with await self.store.conn() as c:
            await c.execute(
                "INSERT INTO folders (id, parent_id, name, owner, visibility, seats, zero_retention, confidential, color)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (fid, parent, st["name"], user, st["visibility"], st["seats"], st["zero_retention"], st["confidential"],
                 st["color"]))
            await c.commit()
        return {"id": fid}

    async def update_folder(self, user: str, fid: str, body: dict[str, Any]) -> dict[str, Any]:
        fid = _uuid(fid)
        folders = await self.store.folders()
        ch = chain(folders, fid)
        if not can_see(ch, user):
            raise Refused(404, "no such folder")
        f = ch[-1]
        if f["owner"] != user:
            raise Refused(403, "only the folder's owner changes its settings")
        st = folder_settings(body, current=f)
        parent = f["parent_id"]
        if "parent_id" in body and (body["parent_id"] or None) != parent:
            parent = _uuid(body["parent_id"]) if body["parent_id"] else None
            pch = chain(folders, parent) if parent else []
            if fid in ids_of(pch):
                raise Refused(400, "a folder cannot go inside itself")
            if parent and not can_file(pch, user):
                raise Refused(403, "you cannot move the folder there")
            owner = confidential_owner(ch[:-1])
            if owner is not None and owner != user:
                raise Refused(403, "only the confidential folder's owner moves folders out of it")
            depth = max(len(chain(folders, x)) - len(ch) for x in folders if fid in ids_of(chain(folders, x)))
            if len(pch) + 1 + depth > MAX_DEPTH:
                raise Refused(400, f"folders nest at most {MAX_DEPTH} deep")
        if any(x["id"] != fid and x["parent_id"] == parent and x["name"].lower() == st["name"].lower()
               for x in folders.values()):
            raise Refused(409, "a folder with that name is already there")
        archived = f["archived_at"] is not None
        if "archived" in body:
            archived = bool(body["archived"])
        async with await self.store.conn() as c:
            await c.execute(
                "UPDATE folders SET name=%s, parent_id=%s, visibility=%s, seats=%s, zero_retention=%s, confidential=%s,"
                " color=%s, archived_at = CASE WHEN %s THEN coalesce(archived_at, now()) ELSE NULL END, updated_at=now()"
                " WHERE id=%s",
                (st["name"], parent, st["visibility"], st["seats"], st["zero_retention"], st["confidential"],
                 st["color"], archived, fid))
            await c.commit()
        return {"id": fid}

    # ---- placements

    async def place(self, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """From the council service: where new records sit. Also the one-time move of 7.0's data.
        A record already placed keeps its place (people may have moved it since)."""
        n = 0
        async with await self.store.conn() as c:
            for r in rows:
                rid = _uuid(r.get("run_id"), "record")
                fid = _uuid(r["folder_id"]) if r.get("folder_id") else None
                cur = await c.execute(
                    "INSERT INTO placements (run_id, owner, folder_id, tags, archived_at, created_at, cost_usd, verdict)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (run_id) DO NOTHING",
                    (rid, r.get("owner"), fid, clean_tags(r.get("tags")), r.get("archived_at"),
                     r.get("created_at") or datetime.now(timezone.utc), float(r.get("cost_usd") or 0),
                     (r.get("verdict") or None) and str(r["verdict"])[:300]))
                n += cur.rowcount
            await c.commit()
        return {"placed": n}

    async def import_7_0(self, body: dict[str, Any]) -> dict[str, Any]:
        """The one-time move of Phase 7.0's folders, saved briefs and record places out of the council
        database (scripts/do/66-move-folders-to-library.sh). Keeps ids; anything already here is kept
        as it is, so running it again changes nothing."""
        folders = sorted(body.get("folders") or [], key=lambda f: f.get("depth", 0))
        n = {"folders": 0, "drafts": 0, "placements": 0}
        async with await self.store.conn() as c:
            for f in folders:
                cur = await c.execute(
                    "INSERT INTO folders (id, parent_id, name, owner, visibility, seats, zero_retention, confidential, color,"
                    " archived_at, created_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                    (_uuid(f["id"]), f.get("parent_id"), f["name"], f["owner"], f["visibility"], f.get("seats"),
                     bool(f.get("zero_retention")), bool(f.get("confidential")), f.get("color") or "cobalt",
                     f.get("archived_at"), f.get("created_at") or datetime.now(timezone.utc)))
                n["folders"] += cur.rowcount
            for d in body.get("drafts") or []:
                cur = await c.execute(
                    "INSERT INTO drafts (id, owner, folder_id, brief, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (id) DO NOTHING",
                    (_uuid(d["id"], "draft"), d["owner"], d.get("folder_id"), d["brief"], d["created_at"], d["updated_at"]))
                n["drafts"] += cur.rowcount
            await c.commit()
        n["placements"] = (await self.place(body.get("placements") or []))["placed"]
        return n

    async def update_placements(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        ids = body.get("ids")
        if not isinstance(ids, list) or not ids or len(ids) > 200:
            raise Refused(400, "ids: a list of 1 to 200 record ids")
        ids = [_uuid(i, "record") for i in ids]
        folders = await self.store.folders()
        move = "folder_id" in body
        target = _uuid(body["folder_id"]) if move and body.get("folder_id") else None
        tch: list[dict[str, Any]] = []
        if target:
            tch = chain(folders, target)
            if not can_see(tch, user):
                raise Refused(404, "no such folder")
            if not can_file(tch, user):
                raise Refused(403, "you cannot file records in that folder")
            if is_archived(tch):
                raise Refused(400, "that folder is archived; restore it first")
        add, remove = clean_tags(body.get("add_tags")), clean_tags(body.get("remove_tags"))
        archive = body.get("archived")
        archive = None if archive is None else bool(archive)
        async with await self.store.conn() as c:
            cur = await c.execute("SELECT run_id, folder_id, tags, owner FROM placements WHERE run_id = ANY(%s::uuid[])", (ids,))
            rows = await cur.fetchall()
            if len(rows) != len(ids):
                raise Refused(404, "some of those records are not filed yet; try again in a few minutes")
            for rid, fid, tags, author in rows:
                ch = chain(folders, str(fid)) if fid else []
                if not can_see(ch, user):
                    raise Refused(404, "some of those records do not exist")
                if move:
                    owner = confidential_owner(ch)
                    if owner is not None and owner != user and target != (str(fid) if fid else None):
                        raise Refused(403, "only the confidential folder's owner moves records out of it")
                    if target and not everyone_sees(tch) and author != user and everyone_sees(ch):
                        raise Refused(403, "only a record's author moves it into a private folder")
                await c.execute(
                    "UPDATE placements SET folder_id = %s, tags = %s, archived_at = CASE WHEN %s::boolean IS NULL THEN"
                    " archived_at WHEN %s::boolean THEN coalesce(archived_at, now()) ELSE NULL END WHERE run_id = %s",
                    (target if move else fid, merge_tags(list(tags or []), add, remove), archive, bool(archive), rid))
            await c.commit()
        return {"updated": len(ids)}

    # ---- saved briefs (drafts): private to their author

    async def drafts(self, user: str, folder: str | None) -> list[dict[str, Any]]:
        async with await self.store.conn() as c:
            if folder:
                cur = await c.execute("SELECT id, folder_id, brief, updated_at FROM drafts WHERE owner=%s AND folder_id=%s"
                                      " ORDER BY updated_at DESC", (user, _uuid(folder)))
            else:
                cur = await c.execute("SELECT id, folder_id, brief, updated_at FROM drafts WHERE owner=%s"
                                      " ORDER BY updated_at DESC LIMIT 200", (user,))
            rows = await cur.fetchall()
        return [{"id": str(r[0]), "folder_id": str(r[1]) if r[1] else None, "brief": r[2], "updated_at": r[3].isoformat()}
                for r in rows]

    async def save_draft(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        brief = str(body.get("brief") or "").strip()
        if not brief:
            raise Refused(400, "the brief is empty")
        if len(brief) > MAX_DRAFT:
            raise Refused(413, "brief too long")
        fid = _uuid(body["folder_id"]) if body.get("folder_id") else None
        if fid:
            ch = chain(await self.store.folders(), fid)
            if not can_see(ch, user) or not can_file(ch, user):
                raise Refused(403, "you cannot save briefs in that folder")
        did = body.get("id")
        async with await self.store.conn() as c:
            if did:
                did = _uuid(did, "draft")
                cur = await c.execute("UPDATE drafts SET brief=%s, folder_id=%s, updated_at=now() WHERE id=%s AND owner=%s",
                                      (brief, fid, did, user))
                if cur.rowcount != 1:
                    raise Refused(404, "no such draft")
            else:
                did = str(uuid.uuid4())
                await c.execute("INSERT INTO drafts (id, owner, folder_id, brief) VALUES (%s, %s, %s, %s)",
                                (did, user, fid, brief))
            await c.commit()
        return {"id": did}

    async def delete_draft(self, user: str, did: str) -> None:
        did = _uuid(did, "draft")
        async with await self.store.conn() as c:
            cur = await c.execute("DELETE FROM drafts WHERE id=%s AND owner=%s", (did, user))
            await c.commit()
        if cur.rowcount != 1:
            raise Refused(404, "no such draft")


# ---- saved councils, private to the person who saved them (Phase 7.1)

def _council(r: tuple) -> dict[str, Any]:
    return {"id": str(r[0]), "name": r[1], "scenario": r[2], "seats": r[3], "clerk_model": r[4], "default": r[5],
            "updated_at": r[6].isoformat()}


async def list_councils(store: Store, user: str) -> list[dict[str, Any]]:
    async with await store.conn() as c:
        cur = await c.execute("SELECT id, name, scenario, seats, clerk_model, is_default, updated_at FROM councils"
                              " WHERE owner=%s ORDER BY is_default DESC, lower(name)", (user,))
        return [_council(r) for r in await cur.fetchall()]


async def save_council(store: Store, user: str, body: dict[str, Any], cid: str | None = None) -> dict[str, Any]:
    from psycopg import errors
    from psycopg.types.json import Jsonb
    async with await store.conn() as c:
        current = None
        if cid:
            cid = _uuid(cid, "council")
            cur = await c.execute("SELECT name, scenario, seats, clerk_model FROM councils WHERE id=%s AND owner=%s", (cid, user))
            row = await cur.fetchone()
            if not row:
                raise Refused(404, "no such council")
            current = {"name": row[0], "scenario": row[1], "seats": row[2], "clerk_model": row[3]}
        else:
            cur = await c.execute("SELECT count(*) FROM councils WHERE owner=%s", (user,))
            if (await cur.fetchone())[0] >= MAX_COUNCILS:
                raise Refused(409, f"you can keep up to {MAX_COUNCILS} saved councils; delete one first")
        v = clean_council(body, current)
        make_default = body.get("default")
        try:
            if make_default is True:
                await c.execute("UPDATE councils SET is_default=false WHERE owner=%s AND is_default", (user,))
            if cid:
                await c.execute("UPDATE councils SET name=%s, scenario=%s, seats=%s, clerk_model=%s, updated_at=now()"
                                + (", is_default=%s" if isinstance(make_default, bool) else "") + " WHERE id=%s AND owner=%s",
                                (v["name"], v["scenario"], Jsonb(v["seats"]), v["clerk_model"],
                                 *([make_default] if isinstance(make_default, bool) else []), cid, user))
            else:
                cid = str(uuid.uuid4())
                await c.execute("INSERT INTO councils (id, owner, name, scenario, seats, clerk_model, is_default)"
                                " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                                (cid, user, v["name"], v["scenario"], Jsonb(v["seats"]), v["clerk_model"], make_default is True))
            await c.commit()
        except errors.UniqueViolation:
            raise Refused(409, "you already have a council with that name")
    return next(x for x in await list_councils(store, user) if x["id"] == cid)


async def delete_council(store: Store, user: str, cid: str) -> None:
    cid = _uuid(cid, "council")
    async with await store.conn() as c:
        cur = await c.execute("DELETE FROM councils WHERE id=%s AND owner=%s", (cid, user))
        await c.commit()
    if cur.rowcount != 1:
        raise Refused(404, "no such council")


# ---- the person's look (Phase 7.2)

async def get_preferences(store: Store, user: str) -> dict[str, Any]:
    async with await store.conn() as c:
        cur = await c.execute("SELECT density, theme FROM preferences WHERE owner=%s", (user,))
        row = await cur.fetchone()
    if not row:
        return {**DEFAULT_PREFERENCES, "saved": False}
    return {"density": row[0], "theme": row[1], "saved": True}


async def set_preferences(store: Store, user: str, body: dict[str, Any]) -> dict[str, Any]:
    now = await get_preferences(store, user)
    v = clean_preferences(body, {"density": now["density"], "theme": now["theme"]})
    async with await store.conn() as c:
        await c.execute("INSERT INTO preferences (owner, density, theme) VALUES (%s, %s, %s)"
                        " ON CONFLICT (owner) DO UPDATE SET density=EXCLUDED.density, theme=EXCLUDED.theme,"
                        " updated_at=now()", (user, v["density"], v["theme"]))
        await c.commit()
    log.info("look changed: density=%s theme=%s", v["density"], v["theme"])
    return {**v, "saved": True}


def create_app(settings: Settings | None = None, store: Store | None = None) -> FastAPI:
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        s = settings or Settings()
        state["settings"] = s
        state["library"] = Library(store or Store(s.database_url))
        log.info("library %s ready", VERSION)
        yield

    app = FastAPI(title="Polyclave library", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None,
                  openapi_url=None)

    def authorize(request: Request) -> None:
        got = request.headers.get("authorization", "")
        want = f"Bearer {state['settings'].api_key}"
        if not hmac.compare_digest(got.encode(), want.encode()):
            raise HTTPException(401, "invalid or missing key")

    def lib() -> Library:
        return state["library"]

    def need(user: str | None) -> str:
        if not user:
            raise HTTPException(400, "say who is asking (user)")
        return user

    async def body_of(request: Request) -> Any:
        try:
            return await request.json()
        except ValueError:
            raise HTTPException(400, "body is not JSON")

    async def obj(request: Request) -> dict[str, Any]:
        b = await body_of(request)
        if not isinstance(b, dict):
            raise HTTPException(400, "body must be a JSON object")
        return b

    @app.exception_handler(Refused)
    async def refused(request: Request, exc: Refused):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status)

    @app.get("/healthz")
    async def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz():
        try:
            await lib().store.ping()
        except Exception as e:
            return JSONResponse({"status": "database unavailable", "error": type(e).__name__}, status_code=503)
        return {"status": "ok", "version": VERSION}

    @app.get("/v1/library")
    async def overview(request: Request, user: str | None = None):
        authorize(request)
        return await lib().overview(user or None)

    @app.post("/v1/folders")
    async def create_folder(request: Request, user: str | None = None):
        authorize(request)
        return await lib().create_folder(need(user), await obj(request))

    @app.patch("/v1/folders/{fid}")
    async def update_folder(request: Request, fid: str, user: str | None = None):
        authorize(request)
        return await lib().update_folder(need(user), fid, await obj(request))

    @app.get("/v1/folders/{fid}/rules")
    async def rules(request: Request, fid: str, user: str | None = None):
        authorize(request)
        return await lib().rules_for(user or None, fid)

    @app.get("/v1/selection")
    async def selection(request: Request, folder: str = "all", tag: str | None = None, user: str | None = None):
        authorize(request)
        return await lib().selection(user or None, folder, (tag or "").strip() or None)

    @app.post("/v1/placements")
    async def place(request: Request):
        """From the council service (and the one-time move): one placement or a list."""
        authorize(request)
        b = await body_of(request)
        rows = b if isinstance(b, list) else [b]
        if len(rows) > 5000:
            raise HTTPException(413, "at most 5000 placements a call")
        return await lib().place(rows)

    @app.post("/v1/import")
    async def import_7_0(request: Request):
        authorize(request)
        return await lib().import_7_0(await obj(request))

    @app.post("/v1/placements/lookup")
    async def lookup(request: Request, user: str | None = None):
        authorize(request)
        ids = (await obj(request)).get("ids") or []
        if not isinstance(ids, list) or len(ids) > 500:
            raise HTTPException(400, "ids: a list of at most 500 record ids")
        return await lib().lookup(user or None, [_uuid(i, "record") for i in ids])

    @app.get("/v1/placements/{rid}")
    async def placement(request: Request, rid: str, user: str | None = None):
        authorize(request)
        return await lib().placement(user or None, rid)

    @app.patch("/v1/placements")
    async def update_placements(request: Request, user: str | None = None):
        authorize(request)
        return await lib().update_placements(need(user), await obj(request))

    @app.get("/v1/drafts")
    async def drafts(request: Request, user: str | None = None, folder: str | None = None):
        authorize(request)
        return {"drafts": await lib().drafts(need(user), folder or None)}

    @app.post("/v1/drafts")
    async def save_draft(request: Request, user: str | None = None):
        authorize(request)
        return await lib().save_draft(need(user), await obj(request))

    @app.delete("/v1/drafts/{did}")
    async def delete_draft(request: Request, did: str, user: str | None = None):
        authorize(request)
        await lib().delete_draft(need(user), did)
        return {"deleted": did}

    @app.get("/v1/councils")
    async def councils(request: Request, user: str | None = None):
        """The person's saved councils, the default first."""
        authorize(request)
        return {"councils": await list_councils(lib().store, need(user))}

    @app.post("/v1/councils")
    async def new_council(request: Request, user: str | None = None):
        authorize(request)
        return await save_council(lib().store, need(user), await obj(request))

    @app.patch("/v1/councils/{cid}")
    async def change_council(request: Request, cid: str, user: str | None = None):
        """Rename, change what it holds, or make it (or stop it being) the default."""
        authorize(request)
        return await save_council(lib().store, need(user), await obj(request), cid)

    @app.delete("/v1/councils/{cid}")
    async def remove_council(request: Request, cid: str, user: str | None = None):
        authorize(request)
        await delete_council(lib().store, need(user), cid)
        return {"deleted": cid}

    @app.get("/v1/preferences")
    async def preferences(request: Request, user: str | None = None):
        """The person's density and theme (compact and light until they choose)."""
        authorize(request)
        return await get_preferences(lib().store, need(user))

    @app.put("/v1/preferences")
    async def change_preferences(request: Request, user: str | None = None):
        """Change density, theme or both; a key left out keeps its value."""
        authorize(request)
        return await set_preferences(lib().store, need(user), await obj(request))

    return app


app = create_app() if os.environ.get("LIBRARY_NO_APP") != "1" else None
