import pytest

from scripts.analysis.city_resale_bjflash import decide, diagnostic, signals
from scripts.analysis.run_city_resale_bjflash import records, validate, verify_article


def news(day, p, v):
    return {
        "published": day,
        "price": p,
        "volume": v,
        "cache_id": day,
        "month": "2019-12",
    }


def test_pre_release_only_and_no_count_majority():
    batch = [
        news("2020-01-03", "1", "1"),
        news("2020-01-05", "1", ""),
        news("2020-01-12", "-1", "-1"),
    ]
    ev = signals(batch, "2020-01-12")
    assert ev["F"] == 1 and len(ev["sources"]) == 2
    batch.append(news("2020-01-10", "0", ""))
    ev = signals(batch, "2020-01-12")
    assert ev["P"] == ev["F"] == 0 and ev["V"] == 1
    assert ev["votes"]["P"] == [0, 1]
    assert signals(batch, "2020-02-12")["sources"] == []
    with pytest.raises(ValueError):
        signals(batch, "2020-01-16")


def test_no_hidden_update_or_forced_direction():
    day = "2020-01-12"
    ev = signals([news("2020-01-09", "-1", "1")], day)
    assert decide(2, ev) == {"N": 2, "P": -1, "V": 2, "D": -1, "T": 2, "F": 2}
    assert decide(0, ev)["F"] == 0
    ev = signals([news("2020-01-09", "-1", "-1")], day)
    assert decide(2, ev)["F"] == -1
    assert decide(2, ev)["T"] == 1
    assert set(decide(2, None).values()) == {2}


def test_nowcast_and_six_month_target_are_not_interchangeable():
    row = {
        "P": 1,
        "V": 1,
        "F": 1,
        "D": 0,
        "initial": -1,
        "revision": 1,
        "prior": -1,
        "tick": 1,
        "truth": -1,
    }
    panel = diagnostic([row, {**row, "tick": 0, "V": 0, "F": 0}], False)
    assert panel["P"]["n"] == 2 and panel["P"]["tick_hits"] == 1
    assert panel["F"]["spoiled"] == 1 and panel["F"]["revision_hits"] == 1
    assert panel["F"]["target_hits"] == 0
    assert diagnostic([row, {**row, "V": 0, "F": 0}], True)["P"]["n"] == 1


def test_manifest_boundaries_and_article_fields():
    rows = records()
    r = rows[0]
    assert len(rows) == len({x["cache_id"] for x in rows}) == 67
    for changes in (
        {"month": "2013-04"},
        {"volume": "2"},
        {"price": "1", "price_anchor": ""},
        {"url": "https://example.com/"},
    ):
        with pytest.raises(ValueError):
            validate({**r, **changes})
    raw = '<meta charset="utf-8"><div class="left-time">参与互动()2013年04月02日 07:02</div><div class="left_zw">北京二手住宅网签43780套，环比上升332.5%</div>'.encode()
    verify_article(r, raw)
    with pytest.raises(ValueError, match="unmatched"):
        verify_article({**r, "units": "43781"}, raw)
    with pytest.raises(ValueError, match="unmatched"):
        verify_article({**r, "published": "2013-04-04"}, raw)
