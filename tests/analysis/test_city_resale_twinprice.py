from scripts.analysis.city_resale_twinprice import forecast, reports, schedule, votes


def item(sale, ask, quote="挂牌价"):
    return {"sale": sale, "ask": ask, "ask_quote": quote}


def test_never_pair_reports_or_count_reprints_as_a_majority():
    s = votes([item("+", ""), item("", "+")])
    assert s["B"] == s["V"] == s["D"] == 0 and s["S"] == s["A"] == 1
    assert not votes([item("-", "-")] * 2 + [item("+", "+")])["B"]
    assert not votes([item("+", "0")])["B"]
    s = votes([item("-", "-", "新增房源挂牌价")])
    assert s["B"] == -1 and s["E"] == 0


def test_wrong_way_prices_and_lag_do_not_contaminate_control():
    f = {"F": 2, "N": 0, "J": -1, "K": 1}
    p, s = forecast(f, [item("+", "-")], [item("-", "-")])
    assert p["B"] == 2 and p["R"] == p["A"] == p["V"] == -1
    assert p["S"] == p["D"] == 2 and not s["B"]
    p, _ = forecast(f, [item("-", "-")], [])
    assert p["T"] == -0.5 and p["M"] == -1 and p["L"] == 0
    assert p["B"] == -1 and p["R"] == p["F"] == 2


def test_strict_day_and_month_with_own_edition():
    r = {"published": "2024-08-13", "month": "2024-07", "city": "深圳"}
    day = "2024-08-12"
    rows = [
        {"origin": day, "issued_on": "2024-08-13"},
        {"origin": "2024-09-12", "issued_on": "2024-09-14"},
    ]
    assert not schedule(rows, [r])[0]
    rows[0]["issued_on"] = "2024-08-14"
    calls, prev = schedule(rows, [r])
    assert calls == {(day, "深圳"): [r]} and prev["2024-09-12"] == day


def test_preserve_unusable_articles_in_denominator():
    rs = reports()
    assert len(rs) == 80
    assert {r["city"] for r in rs if not r["month"]} == {"北京", "深圳"}
