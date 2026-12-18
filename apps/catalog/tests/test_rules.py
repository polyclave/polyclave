import pytest

from catalog.rules import Refused, estimate, keeps_label, keeps_nothing, typical


def model(name, usd_in, usd_out, terms="zero-retention", out=1000, sec=10.0):
    return {"name": name, "usd_in": usd_in, "usd_out": usd_out, "active": True, "keeps": keeps_label(terms),
            "keeps_nothing": keeps_nothing(terms), "typical": {"output_tokens": out, "seconds": sec, "answers": 5}}


def test_keeps():
    assert keeps_label("zero-retention") == "nothing" and keeps_nothing("zero-retention")
    assert keeps_label("logged-55-days") == "55 days" and not keeps_nothing("logged-55-days")
    assert keeps_label("unconfirmed") == "unconfirmed" and keeps_label(None) == "unconfirmed"


def test_typical():
    assert typical([])["output_tokens"] == 1200
    t = typical([{"ok": True, "output_tokens": 100, "seconds": 5}, {"ok": False, "output_tokens": 0, "seconds": 300},
                 {"ok": True, "output_tokens": 300, "seconds": 9}, {"ok": True, "output_tokens": 200, "seconds": 7}])
    assert t == {"output_tokens": 200, "seconds": 7.0, "answers": 3}


def test_estimate():
    ms = {"a": model("a", 2, 10, out=1000, sec=12), "b": model("b", 5, 30, "logged-55-days", out=500, sec=20),
          "clerk": model("clerk", 1, 4, out=800, sec=8)}
    budget = {"limit_usd": 100, "spent_usd": 99.99, "left_usd": 0.01, "month": "2026-12"}
    e = estimate(ms, {"brief_chars": 4000, "seats": [{"role": "A", "model": "a"}, {"role": "B", "model": "b"}],
                      "clerk": {"model": "clerk"}, "seat_max_tokens": 4000, "clerk_max_tokens": 6000,
                      "zero_retention": True}, budget)
    # seat a: (1350 in * 2 + 1000 out * 10) / 1M
    assert e["seats"][0]["about_usd"] == pytest.approx(0.0127)
    assert e["seats"][0]["max_usd"] == pytest.approx((1350 * 2 + 4000 * 10) / 1e6)
    assert e["seats"][1]["allowed"] is False and e["allowed"] is False
    assert e["seconds"] == pytest.approx(20 + 8 * 1.5)
    assert e["max_usd"] > e["about_usd"] and not e["fits"] and e["warn"]
    roomy = {**budget, "left_usd": 50}
    e2 = estimate(ms, {"seats": [{"role": "A", "model": "a"}]}, roomy)
    assert e2["fits"] and not e2["warn"] and e2["allowed"]
    with pytest.raises(Refused):
        estimate(ms, {"seats": [{"role": "A", "model": "nope"}]}, roomy)
    with pytest.raises(Refused):
        estimate(ms, {"seats": []}, roomy)


def test_estimate_by_scenario():
    ms = {"a": model("a", 2, 10, out=1000, sec=12), "b": model("b", 1, 4, out=500, sec=20),
          "clerk": model("clerk", 1, 4, out=800, sec=8)}
    budget = {"limit_usd": 100, "spent_usd": 0, "left_usd": 100, "month": "2026-12"}
    two = [{"role": "Drafts", "model": "a"}, {"role": "Checks", "model": "b"}]
    focused = estimate(ms, {"brief_chars": 4000, "seats": two, "clerk": {"model": "clerk"}}, budget)
    draft = estimate(ms, {"brief_chars": 4000, "seats": two, "clerk": {"model": "clerk"}, "scenario": "draft"}, budget)
    full = estimate(ms, {"brief_chars": 4000, "seats": two, "clerk": {"model": "clerk"}, "scenario": "full"}, budget)
    # the check reads the 1000-token draft
    assert draft["seats"][1]["about_usd"] == pytest.approx(((1350 + 1000) * 1 + 500 * 4) / 1e6)
    assert draft["seconds"] == pytest.approx(12 + 20 + 12)       # in turn, then the clerk
    assert focused["seconds"] == pytest.approx(20 + 12)          # at once, then the clerk
    assert full["rounds"] == 2 and full["about_usd"] > focused["about_usd"] and full["seconds"] == pytest.approx(20 + 10 + 12)
    with pytest.raises(Refused):
        estimate(ms, {"seats": [two[0]], "scenario": "draft"}, budget)
    with pytest.raises(Refused):
        estimate(ms, {"seats": two, "scenario": "panel"}, budget)
