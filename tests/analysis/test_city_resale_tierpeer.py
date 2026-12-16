import pytest

from scripts.analysis.city_resale_tierpeer import audit, decide, overlap, replay


def test_strict_majorities_include_neutral_and_require_two_votes():
    flow = {"P": 1, "A": 1}
    tiers = dict.fromkeys("abcdef", 1) | dict.fromkeys("ghijkl", 2)
    signs = dict.fromkeys("abcghijkl", -1) | {"b": 1, "c": 1}
    assert decide(signs, tiers, flow)["a"] == (1, 2, 2, "PABCD")
    assert decide({**signs, "d": 0}, tiers, flow)["a"][3] == "PABCD"
    assert decide({**signs, "d": 0, "e": 0}, tiers, flow)["a"][3] == "D"
    assert decide({"a": -1, "b": 1, "g": -1}, tiers, flow)["a"][3] == "D"
    assert decide({"a": -1, "b": 1, "c": 1, "g": -1}, tiers, flow) == {}


def test_no_report_backfill_and_recent_only_arm():
    tiers = dict.fromkeys("abc", 1) | dict.fromkeys("def", 2)
    signs = dict.fromkeys(tiers, -1) | {"b": 1, "c": 1}
    assert decide(signs, tiers, {"skip": "gap"})["a"][3] == "C"
    assert decide(signs, tiers, {"P": None, "A": 1})["a"][3] == "ABC"
    assert decide(signs, tiers, {"P": 2, "A": 2})["a"][3] == "BC"


def test_mapping_clock_pool_isolation_and_parent_consistency(monkeypatch):
    monkeypatch.setattr(
        "scripts.analysis.city_resale_tierpeer.history", lambda *_: None
    )
    source = {
        "mapping": {"tiers": dict.fromkeys("abcdef", 1), "by": "2023-04-15"},
        "reports": [],
        "extracted_at": "2026-12-15",
    }

    def cell(v):
        return {
            "forecast_pct": dict.fromkeys("NLJ", v),
            "forecast_sign": {"J": v},
            "observed_pct": 1,
            "observed_sign": 1,
            "rank": {},
        }

    w = {
        "cities": {k: cell(1 if k in "bc" else -1) for k in "abcdef"},
        "tier_flow": {"skip": "missing"},
        "issued_on": "2023-04-15",
    }
    g = {
        "groups": {"joint": list("adef"), "market16": list("bc")},
        "windows": [w, {**w, "issued_on": "2023-04-16"}],
    }
    x, y = replay(g, {}, 2, source)
    assert x["cities"]["a"]["peer"] is None
    assert y["cities"]["a"]["peer"] == (1, 0, 3)
    w["tier_flow"] = {"skip": "stale"}
    with pytest.raises(ValueError, match="pairing"):
        replay(g, {}, 2, source)


def test_alignment_sums_same_tier_and_excludes_seen_city_month():
    w = {
        "origin": "2026-02-12",
        "reference_month": "2025-12",
        "tier_flow": {"P": 1},
        "cities": {
            k: {"peer": (1, 3, 4), "flags": "PABCD", "observed_sign": 1}
            for k in ("广州", "x")
        },
    }
    z = audit([w, {**w, "tier_flow": {"P": None}, "cities": {}}], [])
    assert z["null"]["shifts"] == [0, 0]
    z = audit([w], list(w["cities"]))
    assert z["counts"]["P_without_example"] == 1
    assert z["null"]["shifts"] == [2]
    assert overlap(z["ledger"], z["ledger"][:1])["P"] == {"common": 1, "distinct": 2}
