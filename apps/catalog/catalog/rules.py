"""The catalog's rules, with no database: what a provider keeps, a model's typical answer, the
estimate for a council and whether it fits the month's budget. Phase 7.1 step 2, ADR 0022."""

from __future__ import annotations

import re
from statistics import median
from typing import Any

# What a seat is assumed to need when a model has no history yet
DEFAULT_OUTPUT_TOKENS = 1200
DEFAULT_SECONDS = 15.0
# Words around the brief: the role prompt for a seat, the clerk's instructions and the record's data
SEAT_OVERHEAD_TOKENS = 350
CLERK_OVERHEAD_TOKENS = 600
# The clerk is called twice: the summary, then the record's data (about half as long again)
CLERK_CALLS = 1.5
HISTORY = 50          # typical = the median of the last 50 answers
CHARS_PER_TOKEN = 4


class Refused(Exception):
    """A request the rules do not allow; status is the HTTP status to answer with."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


def keeps_label(terms: str | None) -> str:
    """The provider's data terms (platform/charts/models/values.yaml, ADR 0016) in plain words."""
    t = (terms or "").strip().lower()
    if t == "zero-retention":
        return "nothing"
    m = re.fullmatch(r"logged-(\d+)-days?", t)
    if m:
        return f"{m.group(1)} days"
    return t or "unconfirmed"


def keeps_nothing(terms: str | None) -> bool:
    return (terms or "").strip().lower() == "zero-retention"


def typical(answers: list[dict[str, Any]]) -> dict[str, Any]:
    """A model's typical answer from its last answers (newest first): output tokens and seconds."""
    ok = [a for a in answers if a.get("ok")][:HISTORY]
    if not ok:
        return {"output_tokens": DEFAULT_OUTPUT_TOKENS, "seconds": DEFAULT_SECONDS, "answers": 0}
    return {"output_tokens": int(median(int(a.get("output_tokens") or 0) for a in ok)),
            "seconds": round(float(median(float(a.get("seconds") or 0) for a in ok)), 1),
            "answers": len(ok)}


def price(model: dict[str, Any], tokens_in: float, tokens_out: float) -> float:
    return (tokens_in * model["usd_in"] + tokens_out * model["usd_out"]) / 1_000_000


def seat_about(model: dict[str, Any], brief_chars: int) -> float:
    """What one seat on this model typically costs for a brief of this length (the model picker)."""
    tin = max(0, brief_chars) / CHARS_PER_TOKEN + SEAT_OVERHEAD_TOKENS
    return round(price(model, tin, model["typical"]["output_tokens"]), 6)


def estimate(models: dict[str, dict[str, Any]], body: dict[str, Any], budget: dict[str, Any]) -> dict[str, Any]:
    """The price and time of a council before it is convened.

    "About" uses each model's typical answer length; "at most" uses the answer limits. Time is the
    slowest seat plus the clerk, because the seats answer at the same time."""
    seats = body.get("seats")
    if not isinstance(seats, list) or not seats or len(seats) > 20:
        raise Refused(400, "seats: a list of 1 to 20 {role, model}")
    clerk = body.get("clerk") or {}
    try:
        brief_chars = max(0, int(body.get("brief_chars") or 0))
        seat_max = max(1, int(body.get("seat_max_tokens") or 4000))
        clerk_max = max(1, int(body.get("clerk_max_tokens") or 6000))
    except (TypeError, ValueError):
        raise Refused(400, "brief_chars, seat_max_tokens and clerk_max_tokens are numbers")
    zero = bool(body.get("zero_retention"))
    brief = brief_chars / CHARS_PER_TOKEN

    def model_of(name: Any) -> dict[str, Any]:
        m = models.get(str(name))
        if not m or not m["active"]:
            raise Refused(400, f"unknown model: {str(name)[:60]}")
        return m

    out, about, most, slowest, seat_out = [], 0.0, 0.0, 0.0, 0.0
    for s in seats:
        if not isinstance(s, dict):
            raise Refused(400, "seats: a list of {role, model}")
        m = model_of(s.get("model"))
        t = m["typical"]
        tin = brief + SEAT_OVERHEAD_TOKENS
        a, x = price(m, tin, t["output_tokens"]), price(m, tin, seat_max)
        about, most, slowest = about + a, most + x, max(slowest, t["seconds"])
        seat_out += t["output_tokens"]
        out.append({"role": str(s.get("role") or "")[:40], "model": m["name"], "about_usd": round(a, 6),
                    "max_usd": round(x, 6), "seconds": t["seconds"], "keeps": m["keeps"],
                    "allowed": not zero or m["keeps_nothing"]})
    cm = model_of(clerk.get("model") or "clerk")
    ct = cm["typical"]
    cin = brief + seat_out + CLERK_OVERHEAD_TOKENS
    ca = price(cm, cin, ct["output_tokens"]) * CLERK_CALLS
    cx = price(cm, brief + len(seats) * seat_max + CLERK_OVERHEAD_TOKENS, clerk_max) * CLERK_CALLS
    about, most = about + ca, most + cx
    seconds = round(slowest + ct["seconds"] * CLERK_CALLS, 1)
    left = budget["left_usd"]
    return {
        "seats": out,
        "clerk": {"model": cm["name"], "about_usd": round(ca, 6), "max_usd": round(cx, 6),
                  "seconds": round(ct["seconds"] * CLERK_CALLS, 1), "keeps": cm["keeps"],
                  "allowed": not zero or cm["keeps_nothing"]},
        "about_usd": round(about, 6), "max_usd": round(most, 6), "seconds": seconds,
        "budget": budget,
        # convening is refused when even the typical cost is more than is left; a warning when the
        # answer limits could take it over
        "fits": about <= left,
        "warn": most > left,
        "allowed": all(x["allowed"] for x in out) and (not zero or cm["keeps_nothing"]),
    }
