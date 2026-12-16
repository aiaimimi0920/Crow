from datetime import date

import pytest

from scripts.analysis.city_resale_turninterval import choose, interval, signal


def test_previous_must_be_available_before_previous_call():
    def row(day):
        return {
            "ready": date.fromisoformat(day),
            "end": date.fromisoformat(day),
            "vendor": "wind",
        }

    a = {"2023-02": {"code": "a"}, "2023-03": {"code": "b"}}
    r = {"a": row("2023-02-03"), "b": row("2023-03-10")}
    tag, series = interval(r, a, "2023-03")
    assert tag == "5" and series[0] is r["b"] and series[-1] is r["a"]
    r["a"]["vendor"] = "ifind"
    assert interval(r, a, "2023-03") == ("vendor", None)
    r["a"]["ready"] = date(2023, 2, 12)
    with pytest.raises(ValueError, match="point-in-time"):
        interval(r, a, "2023-03")


def test_three_week_rounding_limit():
    series = [{"cities": {"北京": [100, 2, n, -5]}} for n in (130, 120, 110, 100)]
    series[0]["cities"]["北京"][0] = 111
    assert signal(series, "北京")[0] == "checked"
    series[0]["cities"]["北京"][0] = 112
    assert signal(series, "北京")[0] == "conflict"


def test_reversal_is_separate_from_trend():
    f = dict.fromkeys("DNBP", -1)
    v = {"safe": 1, "center": 1, "week": 2, "year": -2}
    q, tag = choose(f, [1001] * 12, v)
    assert tag == "oppose/reversal" and q["R"] == 0.5 and q["B"] == -1
    q, tag = choose(f, [999] * 6 + [998] * 6, v)
    assert tag == "oppose/trend" and q["R"] == -1 and q["B"] == 0.5
