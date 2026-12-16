import pytest

from scripts.analysis.city_resale_zjvintage import (
    ledger,
    overlay,
    rules,
    select,
    snapshot,
)
from scripts.analysis.city_resale_zjvintage_source import state


def test_vintage_not_backdated_or_future():
    data = ledger()
    assert select(data, "2018-08", "2018-09", "2018-10-31", "latest") == "2018-08"
    assert select(data, "2018-08", "2018-09", "2018-11-01", "latest") == "2018-09"
    assert select(data, "2018-08", "2018-08", "2018-11-01", "latest") == "2018-08"
    assert data["2018-08"]["2018-08"]["state"] == "order"
    assert data["2018-08"]["2018-09"]["a"] == 11395809
    with pytest.raises(ValueError, match="unknown mode"):
        select(data, "2018-08", "2018-09", "2018-11-01", "future")


def test_quarter_is_recovered_only_from_later_copy():
    data = ledger()
    assert select(data, "2020-01", "2020-04", "2020-05-20", "latest") is None
    r = snapshot(data, "2021-06-12", "2021-06-12")
    assert r["O"]["state"] == "gap"
    assert r["latest"]["used"]["2020-02"] == "2020-12"
    assert r["F"]["used"]["2020-02"] == "2020-04"
    assert r["latest"]["last_day"] < "2021-06-12"


def test_scope_and_invalid_release_cannot_be_bypassed():
    data = ledger()
    assert snapshot(data, "2023-06-12", "2023-06-12")["latest"]["state"] == "scope"
    assert snapshot(data, "2018-10-12", "2018-10-12")["latest"]["state"] == "invalid"
    assert (
        state(
            {
                "short": 100,
                "long": 200,
                "household": 303,
                "total": 500,
                "d": 900,
                "a": 1000,
            }
        )
        == "sum"
    )


def test_term_mix_is_not_a_balance_signal():
    pts = [{"long": 500, "household": 1000, "d": 2000} for _ in range(4)]
    pts[0]["long"] = 400
    assert rules(pts)["P"]
    pts[0]["household"] = 700
    f = rules(pts)
    assert f["M"] and not f["P"]
    info = {"latest": {"flags": f}, "O": {"state": "gap"}, "F": {"flags": {"P": True}}}
    z = overlay(2, True, info)
    assert (z["F"], z["M"], z["H"], z["P"], z["O"]) == (-1, -1, 2, 2, 2)
    assert set(overlay(2, False, info).values()) == {2}
