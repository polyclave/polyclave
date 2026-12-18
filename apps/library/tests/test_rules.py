"""The library's rules, without a database."""

import pytest

from library.rules import (Refused, can_file, clean_preferences, can_see, chain, clean_tags, constraints, folder_settings, merge_tags)


def tree(**over):
    f = {
        "top": {"id": "top", "parent_id": None, "name": "Tensor", "owner": "web:mars", "visibility": "shared",
                "seats": None, "zero_retention": False, "confidential": False, "archived_at": None},
        "mid": {"id": "mid", "parent_id": "top", "name": "Patents", "owner": "web:mars", "visibility": "shared",
                "seats": ["Architecture", "Regulatory", "Red team"], "zero_retention": False, "confidential": False,
                "archived_at": None},
        "low": {"id": "low", "parent_id": "mid", "name": "Claims", "owner": "web:ana", "visibility": "shared",
                "seats": ["Architecture", "Red team", "Market"], "zero_retention": True, "confidential": False,
                "archived_at": None},
    }
    for k, v in over.items():
        f[k].update(v)
    return f


def test_constraints_narrow_down_the_path():
    f = tree()
    assert constraints(chain(f, "top"))["roles"] is None
    assert constraints(chain(f, "mid"))["roles"] == ["Architecture", "Regulatory", "Red team"]
    c = constraints(chain(f, "low"))
    assert c["roles"] == ["Architecture", "Red team"] and c["zero_retention"] and c["path"] == "Tensor › Patents › Claims"
    assert constraints([])["path"] == "Unfiled" and constraints([])["roles"] is None


def test_private_and_confidential():
    f = tree(top={"visibility": "private"})
    assert can_see(chain(f, "low"), "web:mars") and not can_see(chain(f, "low"), "web:ana")
    f = tree(mid={"confidential": True})
    assert not can_file(chain(f, "low"), "web:ana") and can_file(chain(f, "low"), "web:mars")
    assert can_file([], "web:anyone")
    with pytest.raises(Refused):
        chain(f, "nope")


def test_settings_and_tags():
    st = folder_settings({"name": "  Market   notes ", "seats": ["Red team", "Red team", "Architecture"]})
    assert st["name"] == "Market notes" and st["seats"] == ["Red team", "Architecture"] and st["color"] == "cobalt"
    for bad in ({"name": ""}, {"name": "x", "seats": []}, {"name": "x", "seats": "all"}, {"name": "x", "visibility": "all"},
                {"name": "x", "color": "#ff0000"}):
        with pytest.raises(Refused):
            folder_settings(bad)
    assert clean_tags([" stable  coin ", "Stable coin", "<b>", "q3"]) == ["stable coin", "b", "q3"]
    assert merge_tags(["a", "B"], ["b", "c"], ["A"]) == ["B", "c"]


def test_preferences_rules():
    assert clean_preferences({}) == {"density": "compact", "theme": "light"}
    assert clean_preferences({"theme": "system"}, {"density": "comfortable", "theme": "dark"}) == \
        {"density": "comfortable", "theme": "system"}
    for bad in ({"theme": "Dark"}, {"density": None}, {"x": 1}):
        with pytest.raises(Refused):
            clean_preferences(bad)
