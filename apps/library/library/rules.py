"""The library's rules, with no database: who sees a folder, who may file in it, and the seat rules
it sets. Tested on their own (tests/test_rules.py).

- A folder is private (its owner only) or shared (every member). A folder inside a private folder
  is seen only by people who can see every folder above it.
- A record without a folder is Unfiled and seen by every member.
- A folder may name the seats (roles) allowed to read briefs convened in it, and may require
  zero-retention seats only. Folders inside inherit these and can only narrow them: the roles
  allowed are the intersection along the path; zero-retention holds if any folder on the path sets it.
  The library states these constraints; the council service applies them to its seats.
- Only a folder's owner changes its settings. In a confidential folder (or below one), only the
  owner files records, moves records out, or makes folders inside it.
- Only a record's author moves it from where everyone sees it into a private folder.
- Each person has a density (compact, the default, or comfortable) and a theme (light, the
  default, dark, or system to follow the device); only that person reads or changes them.
"""

from __future__ import annotations

import re
from typing import Any

MAX_DEPTH = 10
MAX_NAME = 80
MAX_TAGS = 12
MAX_TAG = 32
MAX_ROLES = 20
FOLDER_COLORS = ("cobalt", "graphite", "violet", "teal", "forest", "rose", "amber", "sand")


class Refused(Exception):
    """A request the rules do not allow; status is the HTTP status to answer with."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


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


def ids_of(ch: list[dict[str, Any]]) -> list[str]:
    return [f["id"] for f in ch]


def can_see(ch: list[dict[str, Any]], user: str | None) -> bool:
    return all(f["visibility"] == "shared" or (user is not None and f["owner"] == user) for f in ch)


def everyone_sees(ch: list[dict[str, Any]]) -> bool:
    return all(f["visibility"] == "shared" for f in ch)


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


def constraints(ch: list[dict[str, Any]]) -> dict[str, Any]:
    """What a folder asks of the council: the roles allowed (None: any) and zero-retention."""
    roles: list[str] | None = None
    for f in ch:
        if f.get("seats") is not None:
            roles = list(f["seats"]) if roles is None else [r for r in roles if r in f["seats"]]
    return {
        "folder_id": ch[-1]["id"] if ch else None,
        "path": " › ".join(f["name"] for f in ch) or "Unfiled",
        "roles": roles,
        "zero_retention": any(f.get("zero_retention") for f in ch),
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
    return out[:MAX_TAGS]


def merge_tags(current: list[str], add: list[str], remove: list[str]) -> list[str]:
    gone = {t.lower() for t in remove}
    out = [t for t in current if t.lower() not in gone]
    for t in add:
        if t.lower() not in (x.lower() for x in out):
            out.append(t)
    if len(out) > MAX_TAGS:
        raise Refused(400, f"a record has at most {MAX_TAGS} tags")
    return out


def folder_settings(body: dict[str, Any], current: dict[str, Any] | None = None) -> dict[str, Any]:
    """Checked settings from a request; fields left out keep their current values. Seats are role
    names; the council service decides which of its seats they match."""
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
            if not isinstance(s, list) or len(s) > MAX_ROLES or not all(isinstance(r, str) and 0 < len(r) <= 40 for r in s):
                raise Refused(400, "seats must be a list of role names")
            if not s:
                raise Refused(400, "allow at least one seat")
            s = list(dict.fromkeys(s))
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


# ---- saved councils (Phase 7.1): a scenario, its seats and models and the clerk's model, under a
# name, private to the person who saved it. The models are checked when a brief is convened (the
# council service and the catalog), not here: a saved council may name a model that has since left.
SCENARIOS = ("one", "draft", "focused", "full")
MAX_COUNCILS = 20


def clean_council(body: dict, current: dict | None = None) -> dict:
    """A saved council's name, scenario, seats and clerk, checked; current values where not given."""
    cur = current or {}
    out = {}
    name = body.get("name", cur.get("name"))
    if not isinstance(name, str) or not name.strip() or len(name.strip()) > 60:
        raise Refused(400, "name: 1 to 60 characters")
    out["name"] = " ".join(name.split())
    scenario = body.get("scenario", cur.get("scenario"))
    if scenario not in SCENARIOS:
        raise Refused(400, "scenario: one, draft, focused or full")
    out["scenario"] = scenario
    seats = body.get("seats", cur.get("seats"))
    if not isinstance(seats, list) or not 1 <= len(seats) <= 20:
        raise Refused(400, "seats: a list of 1 to 20 {role, model}")
    clean, roles = [], set()
    for x in seats:
        if not isinstance(x, dict) or not isinstance(x.get("role"), str) or not isinstance(x.get("model"), str) \
                or not x["role"].strip() or not x["model"].strip():
            raise Refused(400, "seats: a list of {role, model}")
        role = x["role"].strip()[:40]
        if role in roles:
            raise Refused(400, f"seat {role} is listed twice")
        roles.add(role)
        clean.append({"role": role, "model": x["model"].strip()[:120]})
    out["seats"] = clean
    clerk = body.get("clerk_model", cur.get("clerk_model"))
    out["clerk_model"] = clerk.strip()[:120] if isinstance(clerk, str) and clerk.strip() else None
    return out


# ---- the person's look (Phase 7.2): density and theme, private to them

DENSITIES = ("compact", "comfortable")
THEMES = ("light", "dark", "system")
DEFAULT_PREFERENCES = {"density": "compact", "theme": "light"}


def clean_preferences(body: dict, current: dict | None = None) -> dict:
    """The person's density and theme after a change; a key left out keeps its value."""
    if not isinstance(body, dict):
        raise Refused(400, "send density and theme as a JSON object")
    unknown = set(body) - {"density", "theme"}
    if unknown:
        raise Refused(400, "only density and theme can be set")
    out = dict(current or DEFAULT_PREFERENCES)
    if "density" in body:
        if body["density"] not in DENSITIES:
            raise Refused(400, "density is compact or comfortable")
        out["density"] = body["density"]
    if "theme" in body:
        if body["theme"] not in THEMES:
            raise Refused(400, "theme is light, dark or system")
        out["theme"] = body["theme"]
    return out
