"""Folders, tags, archive and saved briefs for the council's decision records (Phase 7.0).

Rules, in plain words:
- A folder is private (its owner only) or shared (every member). A folder inside a private folder
  is seen only by people who can see every folder above it.
- Records without a folder are "Unfiled" and seen by every member, as before.
- A folder can limit which seats may read briefs convened in it: a list of roles, and/or
  "zero-retention only" (seats whose provider keeps nothing). Sub-folders inherit their parents'
  limits and can only narrow them: the effective rule is the intersection along the path.
- Only a folder's owner changes its settings. In a confidential folder (or below one), only the
  owner may also file records into it, move records out of it, or create folders inside it.
- Archiving hides a folder or record from the lists; nothing is deleted, and it can be restored.
- Every record keeps a copy of the rules that applied when it ran.

The pure functions here hold the rules and are tested without a database; Library does the SQL.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

MAX_DEPTH = 10
MAX_NAME = 80
MAX_TAGS = 12
MAX_TAG = 32
MAX_DRAFT = 60000

# A folder's color, picked by its owner from a set built on the seat colors (Phase 7.0 look).
# The service keeps the name; the front end draws the color.
FOLDER_COLORS = ("cobalt", "graphite", "violet", "teal", "forest", "rose", "amber", "sand")

LIBRARY_SCHEMA = """
CREATE TABLE IF NOT EXISTS council_folders (
  id              uuid PRIMARY KEY,
  parent_id       uuid REFERENCES council_folders(id),
  name            text NOT NULL,
  owner           text NOT NULL,
  visibility      text NOT NULL CHECK (visibility IN ('private', 'shared')),
  seats           text[],
  zero_retention  boolean NOT NULL DEFAULT false,
  confidential    boolean NOT NULL DEFAULT false,
  archived_at     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS council_folders_parent ON council_folders (parent_id);
ALTER TABLE council_folders ADD COLUMN IF NOT EXISTS color text NOT NULL DEFAULT 'cobalt';
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS folder_id uuid REFERENCES council_folders(id);
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS tags text[] NOT NULL DEFAULT '{}';
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS archived_at timestamptz;
ALTER TABLE council_runs ADD COLUMN IF NOT EXISTS rules jsonb;
CREATE INDEX IF NOT EXISTS council_runs_folder ON council_runs (folder_id);
CREATE INDEX IF NOT EXISTS council_runs_tags ON council_runs USING gin (tags);
CREATE TABLE IF NOT EXISTS council_drafts (
  id          uuid PRIMARY KEY,
  owner       text NOT NULL,
  folder_id   uuid REFERENCES council_folders(id),
  brief       text NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  updated_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS council_drafts_owner ON council_drafts (owner, folder_id);
"""


class Refused(Exception):
    """A request the rules do not allow; status is the HTTP status to answer with."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


# ------------------------------------------------------------------ the rules (no database)

def chain(folders: dict[str, dict[str, Any]], fid: str | None) -> list[dict[str, Any]]:
    """The folders from the top down to fid; empty for Unfiled. Raises if fid is unknown."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    while fid:
        f = folders.get(fid)
        if f is None or fid in seen:
            raise Refused(404, "no such folder")
        seen.add(fid)
        out.append(f)
        fid = f.get("parent_id")
    return list(reversed(out))


def can_see(ch: list[dict[str, Any]], user: str | None) -> bool:
    return all(f["visibility"] == "shared" or (user is not None and f["owner"] == user) for f in ch)


def confidential_owner(ch: list[dict[str, Any]]) -> str | None:
    """The owner of the nearest confidential folder on the path, if any."""
    for f in reversed(ch):
        if f.get("confidential"):
            return f["owner"]
    return None


def can_file(ch: list[dict[str, Any]], user: str | None) -> bool:
    """May this person put records (or new folders) here? Unfiled is open to everyone."""
    if not ch:
        return True
    if not can_see(ch, user):
        return False
    owner = confidential_owner(ch)
    if owner is not None:
        return owner == user
    f = ch[-1]
    return f["visibility"] == "shared" or f["owner"] == user


def is_archived(ch: list[dict[str, Any]]) -> bool:
    return any(f.get("archived_at") for f in ch)


def effective_rules(ch: list[dict[str, Any]], seats: list[dict[str, Any]]) -> dict[str, Any]:
    """The seats a brief convened here may reach, and why."""
    allowed = [s["role"] for s in seats]
    zero = any(f.get("zero_retention") for f in ch)
    for f in ch:
        if f.get("seats") is not None:
            allowed = [r for r in allowed if r in f["seats"]]
    if zero:
        keeps = {s["role"]: s.get("keeps") for s in seats}
        allowed = [r for r in allowed if keeps.get(r) == "nothing"]
    return {
        "folder_id": ch[-1]["id"] if ch else None,
        "path": " › ".join(f["name"] for f in ch) or "Unfiled",
        "seats": allowed,
        "limited": len(allowed) < len(seats),
        "zero_retention": zero,
        "confidential": confidential_owner(ch) is not None,
    }


def clean_name(name: Any) -> str:
    name = re.sub(r"\s+", " ", str(name or "")).strip()
    if not name:
        raise Refused(400, "give the folder a name")
    if len(name) > MAX_NAME:
        raise Refused(400, f"folder names are at most {MAX_NAME} characters")
    return name


def clean_tags(tags: Any) -> list[str]:
    if tags is None:
        return []
    if not isinstance(tags, list):
        raise Refused(400, "tags must be a list")
    out: list[str] = []
    for t in tags:
        t = re.sub(r"[^\w .&/-]", "", re.sub(r"\s+", " ", str(t))).strip()[:MAX_TAG]
        if t and t.lower() not in (x.lower() for x in out):
            out.append(t)
    return out


def merge_tags(current: list[str], add: list[str], remove: list[str]) -> list[str]:
    gone = {t.lower() for t in remove}
    out = [t for t in current if t.lower() not in gone]
    for t in add:
        if t.lower() not in (x.lower() for x in out):
            out.append(t)
    if len(out) > MAX_TAGS:
        raise Refused(400, f"a record has at most {MAX_TAGS} tags")
    return out


def folder_settings(body: dict[str, Any], roles: list[str], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """Checked settings from a request; fields left out keep their current values."""
    cur = current or {"visibility": "private", "seats": None, "zero_retention": False, "confidential": False,
                      "color": "cobalt"}
    out = dict(cur)
    if "name" in body or current is None:
        out["name"] = clean_name(body.get("name"))
    if "visibility" in body:
        if body["visibility"] not in ("private", "shared"):
            raise Refused(400, "visibility is private or shared")
        out["visibility"] = body["visibility"]
    if "seats" in body:
        s = body["seats"]
        if s is not None:
            if not isinstance(s, list) or any(r not in roles for r in s):
                raise Refused(400, "seats must be a list of the council's roles")
            if not s:
                raise Refused(400, "allow at least one seat")
            s = [r for r in roles if r in s]
            if s == roles:
                s = None
        out["seats"] = s
    for k in ("zero_retention", "confidential"):
        if k in body:
            out[k] = bool(body[k])
    if "color" in body:
        if body["color"] not in FOLDER_COLORS:
            raise Refused(400, "color is one of: " + ", ".join(FOLDER_COLORS))
        out["color"] = body["color"]
    out.setdefault("color", "cobalt")
    return out


def describe_folders(folders: dict[str, dict[str, Any]], counts: dict[str, int], user: str | None,
                     seats: list[dict[str, Any]], stats: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """The folders this person can see, each with its path, rules and record counts
    (its own and with everything below it), and, with stats, this month's runs and cost and the
    latest verdict, all counted with everything below it."""
    stats = stats or {}
    visible = {}
    for fid in folders:
        ch = chain(folders, fid)
        if can_see(ch, user):
            visible[fid] = ch
    total = {fid: counts.get(fid, 0) for fid in visible}
    for fid, ch in visible.items():
        for anc in ch[:-1]:
            if anc["id"] in total:
                total[anc["id"]] += counts.get(fid, 0)
    month = {fid: {"runs": 0, "cost": 0.0, "latest": None} for fid in visible}
    for fid, ch in visible.items():
        st = stats.get(fid)
        if not st or is_archived(ch):
            continue
        for anc in ch:
            if anc["id"] in month:
                m = month[anc["id"]]
                m["runs"] += st["runs"]
                m["cost"] += st["cost"]
                if st.get("latest") and (m["latest"] is None or st["latest"]["at"] > m["latest"]["at"]):
                    m["latest"] = st["latest"]
    out = []
    for fid, ch in visible.items():
        f = ch[-1]
        out.append({
            "id": fid, "parent_id": f.get("parent_id"), "name": f["name"], "owner": f["owner"],
            "color": f.get("color") or "cobalt", "month_runs": month[fid]["runs"],
            "month_cost": round(month[fid]["cost"], 6), "latest": month[fid]["latest"],
            "mine": f["owner"] == user, "visibility": f["visibility"], "seats": f.get("seats"),
            "zero_retention": f.get("zero_retention", False), "confidential": f.get("confidential", False),
            "archived": bool(f.get("archived_at")), "archived_above": is_archived(ch[:-1]),
            "depth": len(ch) - 1, "count": counts.get(fid, 0), "total": total[fid],
            "can_file": can_file(ch, user),
            "rules": effective_rules(ch, seats),
        })
    out.sort(key=lambda d: [x["name"].lower() for x in chain(folders, d["id"])])
    return out


# ------------------------------------------------------------------ the database

class Library:
    """Folders, tags, archive and drafts in PostgreSQL, next to the decision records."""

    def __init__(self, records: Any) -> None:
        self.records = records

    async def _conn(self):
        await self.records.ensure_schema()
        return await self.records._conn()

    async def folders(self) -> dict[str, dict[str, Any]]:
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT id, parent_id, name, owner, visibility, seats, zero_retention, confidential, archived_at, color"
                " FROM council_folders")
            rows = await cur.fetchall()
        return {str(r[0]): {"id": str(r[0]), "parent_id": str(r[1]) if r[1] else None, "name": r[2], "owner": r[3],
                            "visibility": r[4], "seats": list(r[5]) if r[5] is not None else None,
                            "zero_retention": r[6], "confidential": r[7],
                            "archived_at": r[8].isoformat() if r[8] else None, "color": r[9]} for r in rows}

    async def counts(self) -> tuple[dict[str, int], int, dict[str, int]]:
        """Live records per folder, live Unfiled records, and live records per tag (per folder)."""
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT folder_id, count(*) FROM council_runs WHERE archived_at IS NULL GROUP BY folder_id")
            per = {str(r[0]) if r[0] else "": r[1] for r in await cur.fetchall()}
        unfiled = per.pop("", 0)
        return per, unfiled, {}

    async def tags(self, visible: list[str]) -> list[dict[str, Any]]:
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT t, count(*) FROM council_runs, unnest(tags) t WHERE archived_at IS NULL"
                " AND (folder_id IS NULL OR folder_id = ANY(%s::uuid[])) GROUP BY t ORDER BY count(*) DESC, t",
                (visible,))
            return [{"tag": r[0], "count": r[1]} for r in await cur.fetchall()]

    async def stats(self) -> dict[str, dict[str, Any]]:
        """Per folder ("" for Unfiled): live runs and cost this month, and the latest verdict."""
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT folder_id, count(*), coalesce(sum(cost_usd), 0) FROM council_runs"
                " WHERE archived_at IS NULL AND created_at >= date_trunc('month', now()) GROUP BY folder_id")
            out = {str(r[0]) if r[0] else "": {"runs": r[1], "cost": float(r[2]), "latest": None}
                   for r in await cur.fetchall()}
            cur = await conn.execute(
                "SELECT DISTINCT ON (folder_id) folder_id, id, created_at, clerk->'structure'->>'verdict'"
                " FROM council_runs WHERE archived_at IS NULL ORDER BY folder_id, created_at DESC")
            for r in await cur.fetchall():
                k = str(r[0]) if r[0] else ""
                out.setdefault(k, {"runs": 0, "cost": 0.0, "latest": None})["latest"] = {
                    "id": str(r[1]), "at": r[2].isoformat(), "verdict": r[3]}
        return out

    async def overview(self, user: str | None, seats: list[dict[str, Any]]) -> dict[str, Any]:
        folders = await self.folders()
        per, unfiled, _ = await self.counts()
        stats = await self.stats()
        listed = describe_folders(folders, per, user, seats, stats)
        live = [f["id"] for f in listed if not f["archived"] and not f["archived_above"]]
        async with await self._conn() as conn:
            cur = await conn.execute(
                "SELECT count(*) FILTER (WHERE r.archived_at IS NOT NULL OR f.archived_at IS NOT NULL)"
                " FROM council_runs r LEFT JOIN council_folders f ON f.id = r.folder_id"
                " WHERE r.folder_id IS NULL OR r.folder_id = ANY(%s::uuid[])", ([f["id"] for f in listed],))
            archived = (await cur.fetchone())[0]
        return {
            "folders": listed,
            "unfiled": unfiled,
            "all": unfiled + sum(per.get(fid, 0) for fid in live),
            "archived": archived + sum(1 for f in listed if f["archived"] and not f["archived_above"]),
            "tags": await self.tags(live),
            "month": {"runs": stats.get("", {}).get("runs", 0) + sum(f["month_runs"] for f in listed if f["depth"] == 0),
                      "cost": round(stats.get("", {}).get("cost", 0.0)
                                    + sum(f["month_cost"] for f in listed if f["depth"] == 0), 6)},
            "unfiled_latest": stats.get("", {}).get("latest"),
            "colors": list(FOLDER_COLORS),
            "seats": [{"role": s["role"], "model": s["model"], "color": s.get("color"), "keeps": s.get("keeps")}
                      for s in seats],
        }

    async def create_folder(self, user: str, body: dict[str, Any], roles: list[str]) -> dict[str, Any]:
        folders = await self.folders()
        parent = body.get("parent_id") or None
        ch = chain(folders, parent) if parent else []
        if parent and not can_file(ch, user):
            raise Refused(403, "you cannot create folders there")
        if parent and is_archived(ch):
            raise Refused(400, "that folder is archived; restore it first")
        if len(ch) >= MAX_DEPTH:
            raise Refused(400, f"folders nest at most {MAX_DEPTH} deep")
        st = folder_settings(body, roles)
        if any(f["parent_id"] == parent and f["name"].lower() == st["name"].lower() and can_see(chain(folders, f["id"]), user)
               for f in folders.values()):
            raise Refused(409, "a folder with that name is already there")
        fid = str(uuid.uuid4())
        async with await self._conn() as conn:
            await conn.execute(
                "INSERT INTO council_folders (id, parent_id, name, owner, visibility, seats, zero_retention, confidential,"
                " color) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (fid, parent, st["name"], user, st["visibility"], st["seats"], st["zero_retention"], st["confidential"],
                 st["color"]))
            await conn.commit()
        return {"id": fid}

    async def update_folder(self, user: str, fid: str, body: dict[str, Any], roles: list[str]) -> dict[str, Any]:
        folders = await self.folders()
        ch = chain(folders, fid)
        if not can_see(ch, user):
            raise Refused(404, "no such folder")
        f = ch[-1]
        if f["owner"] != user:
            raise Refused(403, "only the folder's owner changes its settings")
        st = folder_settings(body, roles, current=f)
        parent = f["parent_id"]
        if "parent_id" in body and (body["parent_id"] or None) != parent:
            parent = body["parent_id"] or None
            pch = chain(folders, parent) if parent else []
            if any(x["id"] == fid for x in pch):
                raise Refused(400, "a folder cannot go inside itself")
            if parent and not can_file(pch, user):
                raise Refused(403, "you cannot move the folder there")
            owner = confidential_owner(ch[:-1])
            if owner is not None and owner != user:
                raise Refused(403, "only the confidential folder's owner moves folders out of it")
            depth = max(len(chain(folders, x)) - len(ch) for x in folders if fid in [c["id"] for c in chain(folders, x)])
            if len(pch) + 1 + depth > MAX_DEPTH:
                raise Refused(400, f"folders nest at most {MAX_DEPTH} deep")
        if any(x["id"] != fid and x["parent_id"] == parent and x["name"].lower() == st["name"].lower()
               for x in folders.values()):
            raise Refused(409, "a folder with that name is already there")
        archived = f["archived_at"] is not None
        if "archived" in body:
            archived = bool(body["archived"])
        async with await self._conn() as conn:
            await conn.execute(
                "UPDATE council_folders SET name=%s, parent_id=%s, visibility=%s, seats=%s, zero_retention=%s,"
                " confidential=%s, color=%s, archived_at = CASE WHEN %s THEN coalesce(archived_at, now()) ELSE NULL END,"
                " updated_at=now() WHERE id=%s",
                (st["name"], parent, st["visibility"], st["seats"], st["zero_retention"], st["confidential"],
                 st["color"], archived, fid))
            await conn.commit()
        return {"id": fid}

    async def rules_for(self, user: str | None, fid: str | None, seats: list[dict[str, Any]]) -> dict[str, Any]:
        """The rules for convening in a folder; refuses folders this person cannot use."""
        if not fid:
            return effective_rules([], seats)
        folders = await self.folders()
        ch = chain(folders, fid)
        if not can_see(ch, user):
            raise Refused(404, "no such folder")
        if not can_file(ch, user):
            raise Refused(403, "you cannot convene the council in that folder")
        if is_archived(ch):
            raise Refused(400, "that folder is archived; restore it first")
        return effective_rules(ch, seats)

    async def visible_ids(self, user: str | None) -> tuple[dict[str, dict[str, Any]], list[str]]:
        folders = await self.folders()
        return folders, [fid for fid in folders if can_see(chain(folders, fid), user)]

    async def list_runs(self, user: str | None, folder: str, tag: str | None, q: str | None,
                        limit: int, offset: int) -> dict[str, Any]:
        from .app import summarize_row
        folders, visible = await self.visible_ids(user)
        live = [fid for fid in visible if not is_archived(chain(folders, fid))]
        where, args = [], []
        if folder == "archive":
            where.append("(r.archived_at IS NOT NULL OR (r.folder_id IS NOT NULL AND r.folder_id <> ALL(%s::uuid[])))")
            args.append(live)
            where.append("(r.folder_id IS NULL OR r.folder_id = ANY(%s::uuid[]))")
            args.append(visible)
        else:
            where.append("r.archived_at IS NULL")
            if folder == "all":
                where.append("(r.folder_id IS NULL OR r.folder_id = ANY(%s::uuid[]))")
                args.append(live)
            elif folder == "unfiled":
                where.append("r.folder_id IS NULL")
            else:
                if folder not in visible:
                    raise Refused(404, "no such folder")
                below = [fid for fid in live if folder in [c["id"] for c in chain(folders, fid)]]
                where.append("r.folder_id = ANY(%s::uuid[])")
                args.append(below)
        if tag:
            where.append("r.tags @> ARRAY[%s]::text[]")
            args.append(tag)
        if q:
            where.append("(r.brief::text ILIKE %s OR coalesce(r.clerk->'structure'->>'verdict', '') ILIKE %s)")
            like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            args += [like, like]
        sql = ("SELECT r.id, r.created_at, r.status, jsonb_array_length(r.seats),"
               " (SELECT count(*) FROM jsonb_array_elements(r.seats) s WHERE s->>'ok' = 'true'),"
               " r.cost_usd, r.duration_ms, r.user_ref, r.clerk->'structure', r.brief, r.folder_id, r.tags, r.archived_at,"
               " (SELECT jsonb_object_agg(s->>'role', s->>'model') FROM jsonb_array_elements(r.seats) s)"
               " FROM council_runs r WHERE " + " AND ".join(where) +
               " ORDER BY r.created_at DESC LIMIT %s OFFSET %s")
        async with await self._conn() as conn:
            cur = await conn.execute(sql, (*args, limit + 1, offset))
            rows = await cur.fetchall()
        runs = []
        for r in rows[:limit]:
            d = summarize_row(r[:10])
            fid = str(r[10]) if r[10] else None
            models = r[13] or {}
            # which seat each colored bar is, for the label shown on hover
            d["lean_seats"] = [{"role": role, "model": models.get(role), "lean": lean}
                               for role, lean in zip(d.pop("lean_roles"), d["leans"])]
            d.update({"folder_id": fid, "tags": list(r[11] or []), "archived": r[12] is not None,
                      "folder_path": " › ".join(f["name"] for f in chain(folders, fid)) if fid else "Unfiled"})
            runs.append(d)
        return {"runs": runs, "more": len(rows) > limit}

    async def run_visible(self, user: str | None, run: dict[str, Any]) -> bool:
        fid = run.get("folder_id")
        if not fid:
            return True
        folders = await self.folders()
        try:
            return can_see(chain(folders, fid), user)
        except Refused:
            return False

    async def update_runs(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        ids = body.get("ids")
        if not isinstance(ids, list) or not ids or len(ids) > 200:
            raise Refused(400, "ids: a list of 1 to 200 record ids")
        try:
            ids = [str(uuid.UUID(str(i))) for i in ids]
        except ValueError:
            raise Refused(400, "ids: not record ids")
        folders = await self.folders()
        move = "folder_id" in body
        target = body.get("folder_id") or None
        if move and target:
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
        async with await self._conn() as conn:
            cur = await conn.execute("SELECT id, folder_id, tags, user_ref FROM council_runs WHERE id = ANY(%s::uuid[])",
                                     (ids,))
            rows = await cur.fetchall()
            if len(rows) != len(ids):
                raise Refused(404, "some of those records do not exist")
            for rid, fid, tags, author in rows:
                ch = chain(folders, str(fid)) if fid else []
                if not can_see(ch, user):
                    raise Refused(404, "some of those records do not exist")
                if move:
                    owner = confidential_owner(ch)
                    if owner is not None and owner != user and (target or None) != (str(fid) if fid else None):
                        raise Refused(403, "only the confidential folder's owner moves records out of it")
                    # nobody hides a colleague's record: only its author moves it where others cannot see it
                    if target and not all(f["visibility"] == "shared" for f in tch) and author != user \
                            and can_see(ch, None):
                        raise Refused(403, "only a record's author moves it into a private folder")
                new_tags = merge_tags(list(tags or []), add, remove)
                await conn.execute(
                    "UPDATE council_runs SET folder_id = %s, tags = %s,"
                    " archived_at = CASE WHEN %s::boolean IS NULL THEN archived_at WHEN %s::boolean THEN coalesce(archived_at, now())"
                    " ELSE NULL END"
                    " WHERE id = %s",
                    (target if move else fid, new_tags, archive, bool(archive), rid))
            await conn.commit()
        return {"updated": len(ids)}

    # ---- saved briefs (drafts): private to their author

    async def drafts(self, user: str, folder: str | None) -> list[dict[str, Any]]:
        async with await self._conn() as conn:
            if folder:
                cur = await conn.execute(
                    "SELECT id, folder_id, brief, updated_at FROM council_drafts WHERE owner=%s AND folder_id=%s"
                    " ORDER BY updated_at DESC", (user, folder))
            else:
                cur = await conn.execute(
                    "SELECT id, folder_id, brief, updated_at FROM council_drafts WHERE owner=%s"
                    " ORDER BY updated_at DESC LIMIT 200", (user,))
            rows = await cur.fetchall()
        return [{"id": str(r[0]), "folder_id": str(r[1]) if r[1] else None, "brief": r[2],
                 "updated_at": r[3].isoformat()} for r in rows]

    async def save_draft(self, user: str, body: dict[str, Any]) -> dict[str, Any]:
        brief = str(body.get("brief") or "").strip()
        if not brief:
            raise Refused(400, "the brief is empty")
        if len(brief) > MAX_DRAFT:
            raise Refused(413, "brief too long")
        fid = body.get("folder_id") or None
        if fid:
            folders = await self.folders()
            ch = chain(folders, fid)
            if not can_see(ch, user) or not can_file(ch, user):
                raise Refused(403, "you cannot save briefs in that folder")
        did = body.get("id")
        async with await self._conn() as conn:
            if did:
                try:
                    did = str(uuid.UUID(str(did)))
                except ValueError:
                    raise Refused(404, "no such draft")
                cur = await conn.execute(
                    "UPDATE council_drafts SET brief=%s, folder_id=%s, updated_at=now() WHERE id=%s AND owner=%s",
                    (brief, fid, did, user))
                if cur.rowcount != 1:
                    raise Refused(404, "no such draft")
            else:
                did = str(uuid.uuid4())
                await conn.execute("INSERT INTO council_drafts (id, owner, folder_id, brief) VALUES (%s, %s, %s, %s)",
                                   (did, user, fid, brief))
            await conn.commit()
        return {"id": did}

    async def delete_draft(self, user: str, did: str) -> None:
        try:
            did = str(uuid.UUID(did))
        except ValueError:
            raise Refused(404, "no such draft")
        async with await self._conn() as conn:
            cur = await conn.execute("DELETE FROM council_drafts WHERE id=%s AND owner=%s", (did, user))
            await conn.commit()
        if cur.rowcount != 1:
            raise Refused(404, "no such draft")
