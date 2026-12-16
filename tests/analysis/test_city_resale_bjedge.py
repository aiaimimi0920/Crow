from datetime import date

import pytest

from scripts.analysis.city_registered_volume import Record
from scripts.analysis.city_resale_bjedge import freeze, registered, restrict, score
from scripts.analysis.city_resale_bjflash import signals
from scripts.analysis.run_city_resale_bjedge import edges, verify


def test_short_edge_compares_matched_price_without_inventing_a_block():
    c = {"forecast_pct": {"U": 1, "N": 1}, "observed_sign": -1, "observed_pct": -1}
    days = ["2012-01-12", "2012-02-12"]
    rows = [{"origin": t, "cities": {"北京": c}} for t in days]
    ev = {"P": -1, "V": 1, "F": 0, "D": -1}
    data = {days[0]: ev, days[1]: {**ev, "V": 0, "D": 0}}
    result = score(rows, data)
    assert result["n"] == 2 and "intervals" not in result
    assert result["pairs"]["F-M"]["net"] == -1
    assert result["pairs"]["P-N"]["net"] == 2


def test_registration_clock_publication_range_and_month_length():
    t = date(2024, 3, 12)
    jan, feb = date(2024, 1, 1), date(2024, 2, 1)
    first = Record(jan, jan.replace(day=31), feb, 100)
    last = Record(feb, feb.replace(day=29), t.replace(day=1), 99)
    data = {
        jan: [first],
        feb: [
            last,
            Record(feb, last.end, t, 110),
            Record(feb, last.end, last.public, 130, indexed=True),
        ],
    }
    assert registered(data, t) == ([[100, 100], [99, 99]], -1)
    assert registered(data, t.replace(day=13))[1] == 0
    assert registered({feb: [last]}, t)[1] == 0
    with pytest.raises(ValueError, match="calendar"):
        registered({feb: [Record(feb, feb.replace(day=25), last.public, 40)]}, t)


def test_late_news_never_overrides_registered_volume():
    article = {
        "cache_id": "id",
        "published": "2024-03-03",
        "month": "2024-02",
        "price": "1",
        "volume": "1",
    }
    with pytest.raises(ValueError, match="override"):
        freeze(["2024-03-12"], [article], {})
    ev = freeze(["2024-03-12"], [{**article, "volume": ""}], {})["2024-03-12"]
    assert ev["P"] == 1 and not ev["F"]


def test_restrictions_cannot_turn_a_conflict_into_a_forecast():
    day = "2014-02-12"
    item = {
        "cache_id": "id",
        "month": "2014-01",
        "published": "2014-02-03",
        "price": "1",
        "volume": "1",
        "price_anchor": "环比上涨",
    }
    bad = {**item, "cache_id": "4-8-5806401", "price": "-1"}
    ev = signals([item, bad], day)
    assert not restrict([item, bad], ev, "clean")["P"]
    single = signals([item], day)
    assert restrict([item], single, "same_article")["F"] == 1
    assert not restrict([item], single, "numeric")["F"]
    assert restrict([{**item, "price_anchor": "上涨0.5%"}], single, "numeric")["F"] == 1
    split = [{**item, "volume": ""}, {**item, "cache_id": "v", "price": ""}]
    assert not restrict(split, signals(split, day), "same_article")["F"]
    assert not restrict([bad], signals([bad], day), "clean")["V"]


def test_legacy_and_new_article_clocks():
    batch = edges()
    assert len(batch) == 31
    for r, cls in [(batch[0], "left_time"), (batch[-1], "content_left_time")]:
        stamp = date.fromisoformat(r["published"]).strftime("%Y年%m月%d日")
        raw = f'<meta charset="utf-8"><div class="{cls}">{stamp}</div><div class="left_zw">北京{r["volume_anchor"]}{r["units"]}套{r["price_anchor"]}</div>'.encode()
        verify(r, raw)
        with pytest.raises(ValueError, match="unmatched"):
            verify({**r, "published": "2010-01-01"}, raw)
