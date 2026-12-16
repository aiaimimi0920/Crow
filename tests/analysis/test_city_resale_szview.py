import pytest

from scripts.analysis.city_resale_szview import CITY, passes, reports, validate
from scripts.analysis.city_resale_visitage import orders
from scripts.analysis.run_city_resale_szview import compare


def test_update_day_and_source_scope_are_pinned():
    rs, acquired = reports()
    assert len(rs) == 10 and acquired.startswith("2026-12-15T")
    for patch in (
        {"id": "12345"},
        {"published": "2019-12-01"},
        {"kind": "skip"},
        {"month": "2019-12"},
        {"city": "北京"},
        {"quote": "带看环比下滑"},
    ):
        with pytest.raises(ValueError):
            validate({**rs[0], **patch})


def test_two_cities_same_month_do_not_vote_together():
    r = reports()[0][0]
    day = "2019-12-12"
    calls = orders(
        [{"origin": day, "issued_on": day}], [{**r, "city": "北京", "side": "-1"}], [r]
    )
    assert calls[day, CITY]["B"] == calls[day, CITY]["G"] == [r]
    assert calls[day, "北京"]["B"][0]["side"] == "-1"


def test_independent_check_requires_both_windows_and_strict_bounds():
    pairs = {a + "-F": {"net": 0} for a in "PZR"}
    pairs["B-F"] = {"net": 1, "mae_delta_pp": 0}
    z = {"pairs": pairs, "intervals": {"12": {"B-F": {"hit_delta_pp": [0.2, 1]}}}}
    stats = {"all": z, "recent": z, "stress": {"spaced": 1, "drop_two": 1, "net": 1}}
    assert passes(stats)
    assert not passes(
        {**stats, "recent": {"pairs": {"B-F": {"net": 0, "mae_delta_pp": 0}}}}
    )
    z["intervals"]["12"]["B-F"]["hit_delta_pp"][0] = 0
    assert not passes(stats)


def test_combined_scores_cannot_mask_changes_to_beijing():
    a = {"scores": dict.fromkeys("FNJK", 0), "by_city": {"北京": {}, "深圳": {}}}
    ref = {"all": a, "recent": a, "ledger": []}
    modified = {**a, "by_city": {"北京": {"B-F": 1}, "深圳": {}}}
    with pytest.raises(ValueError, match="other city"):
        compare({**ref, "all": modified}, ref)
