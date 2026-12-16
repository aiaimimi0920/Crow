import pytest

from scripts.analysis.city_resale_showing import assign, decide, records, votes


def test_edition_and_common_clock_never_backdate_or_repeat():
    rows = [
        {"origin": "2018-04-12", "issued_on": "2018-04-18"},
        {"origin": "2018-05-12", "issued_on": "2018-05-16"},
    ]
    r = {"published": "2018-04-12", "month": "2018-03", "city": "北京"}
    assert assign(rows, [r]) == {("2018-04-12", "北京"): [r]}
    assert assign(rows, [r], True) == {("2018-05-12", "北京"): [r]}
    late = {**r, "published": "2018-04-18"}
    assert assign(rows, [late]) == {("2018-05-12", "北京"): [late]}
    assert not assign(rows, [{**late, "month": "2018-02"}])
    with pytest.raises(ValueError, match="unordered"):
        assign(rows[::-1], [r])


def test_short_conflict_only_vetoes_the_veto_arm():
    month = {"kind": "M", "month": "2022-12", "side": "-1"}
    week = {**month, "kind": "W", "side": "1"}
    s = votes("2023-01-12", [month, week], [])
    assert s["B"] == s["C"] == s["R"] == -1
    assert s["V"] == s["A"] == s["D"] == 0 and s["S"] == 1
    p = decide({"N": 0.5, "K": -1, "J": 2}, s)
    assert p["T"] == p["B"] == -1 and p["V"] == 2 and p["L"] == 1
    assert votes("2023-02-12", [month], [month])["C"] == 0


def test_zero_and_conflict_are_not_resolved_by_majority():
    r = {"kind": "W", "side": "1"}
    assert votes("2023-01-12", [r, r, {"kind": "P", "side": "0"}], [])["S"] == 0
    assert votes("2023-01-12", [r, r, {"kind": "P", "side": "-1"}], [])["S"] == 0
    assert not any(decide({"J": 0, "N": 0, "K": 0}, {"B": -1}).values())


def test_pinned_articles_do_not_imply_monthly_shenzhen_coverage():
    rows = records()
    assert len([r for r in rows if r["kind"] == "M"]) == 13
    assert not any(r["city"] == "深圳" and r["kind"] == "M" for r in rows)
