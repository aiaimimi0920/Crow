from datetime import date

import pytest

from scripts.analysis.city_pmi import authorize, consensus, load, pace, poll, predict
from scripts.analysis.run_city_pmi import replay, stress


def test_source_dates_and_missing_month():
    data = load()
    assert len(data) == 99
    march = "2024-03-12"
    assert not poll(data, march, "2024-03-18")["now"]["visible"]
    assert poll(data, march, "2024-03-19")["now"]["visible"]
    assert poll(data, "2024-04-12", "2024-04-12")["now"]["public"] == "2024-04-11"
    assert not poll(data, "2019-06-12", "2019-06-12")["now"]["strict_visible"]
    assert poll(data, "2020-02-12", "2020-02-12")["now"]["mirrors"] == ["2020-01"]
    del data[date(2024, 2, 1)]
    x = poll(data, march, "2024-03-19")
    assert x["now"] is None and x["lag"]["visible"]
    assert x["votes"]["B"] == 0


def test_exact_ticks_and_announcement_day():
    for d in (-1, 1):
        assert consensus([2 * d, 1 * d]) == 0
        assert consensus([2 * d, 3 * d]) == d
    data = load()
    for i in range(1, 7):
        data[date(2018, i, 1)]["ticks"] = [500 + 2 * (i > 3)] * 8
    t = "2018-07-12"
    votes = poll(data, t, t)["votes"]
    assert votes["B"] == 1 and votes["strict"] == votes["lag"] == 0
    data[date(2018, 6, 1)]["public"] = date.fromisoformat(t)
    info = poll(data, t, t)
    assert info["votes"]["body"] == 1 and info["votes"]["B"] == 0
    assert predict(-2, 1, info, True)["local"] == -2
    data[date(2018, 6, 1)]["release"] = date.fromisoformat(t)
    assert poll(data, t, t)["now"] is None


def event(t, target, ready, net=1, n=1, error=0, panel="elsewhere"):
    return {
        "origin": t + "-12",
        "target": target,
        "ready": ready,
        "vote": 1,
        "actions": [{"gain": net, "panel": panel, "error": error}] * n,
    }


def test_only_mature_nonoverlapping_other_panels():
    def gate(rows, vote=1):
        return authorize(rows, "here", vote, "2024-01-12", "2024-01-12")

    first = event("2022-01", "2022-07", "2022-08-15")
    second = event("2022-07", "2023-01", "2023-02-15")
    hidden = [
        event("2022-05", "2022-11", "2022-12-15"),
        second,
        event("2023-01", "2023-07", "2023-08-15", panel="here"),
        event("2023-06", "2023-12", "2024-01-12"),
        event("2023-07", "2024-01", "2024-02-15"),
    ]
    assert not gate(hidden)["accept"]
    result = gate([first, *hidden])
    assert result["accept"]
    assert [r["origin"] for r in result["evidence"]] == ["2022-07-12", "2022-01-12"]
    assert not gate([first, second], -1)["accept"]
    assert not gate([first, second], 0)["accept"]


def test_month_not_city_weighted():
    a = event("2022-01", "2022-07", "2022-08-15", n=20, error=-1)
    for net, error in [(-1, 0), (1, 2)]:
        b = event("2022-07", "2023-01", "2023-02-15", net=net, error=error)
        assert not authorize([a, b], "here", 1, "2024-01-12", "2024-01-12")["accept"]


def test_price_clock_and_gate():
    cal = {
        date(2018, i, 1): (date(2018, i + 1, 15), {"A": v})
        for i, v in enumerate([99.9, 100, 100, 100.1, 100.3], 2)
    }
    w = {
        "origin": "2018-07-12",
        "issued_on": "2018-07-12",
        "reference_month": "2018-05",
        "cities": {
            "A": {
                "forecast_pct": {"N": -2, "U": -1},
                "observed_pct": 1,
                "observed_sign": 1,
            }
        },
        "target_month": "2019-01",
        "label_ready": "2019-02-15",
    }
    assert pace(cal, w, "initial") == {"A": 0}
    w.update(issued_on="2018-07-15", reference_month="2018-06")
    assert pace(cal, w, "revision") == {"A": 1}
    with pytest.raises(ValueError, match="misaligned"):
        pace(cal, w, "initial")
    data = load()
    for i in range(1, 7):
        data[date(2018, i, 1)]["ticks"] = [490 + (i > 3) * 3] * 8
    proxy = {"primary": {"revision": {"windows": [w]}}}
    cells, trace = replay(proxy, {"primary": cal}, "revision", data)
    c = cells[w["origin"], "A"]
    assert trace[0]["gates"]["primary"] == {"accept": False, "evidence": []}
    assert c["forecast_pct"]["B"] == 1 and c["forecast_pct"]["G"] == -2
    assert predict(-2, 1, trace[0]["survey"], True)["G"] == 1
    assert not any(predict(0, 1, trace[0]["survey"], True).values())


def test_overlapping_cycles_do_not_count_as_separate_wins():
    rows = []
    for i in range(12):
        b = 1 if i in (0, 5, 11) else -1
        rows.append(
            {
                "origin": f"2020-{i + 1:02}-12",
                "cities": {
                    "A": {
                        "forecast_pct": {"N": -1, "B": b},
                        "forecast_sign": {"N": -1, "B": b},
                        "observed_pct": 1,
                        "observed_sign": 1,
                    }
                },
            }
        )
    g = stress(
        rows, "B", {"pairs": {"B-N": {"net": 3}}, "omit_year": {"2020": {"B-N": 0}}}
    )
    assert g["drop_best"] == 1 and g["drop_two"] == 0
