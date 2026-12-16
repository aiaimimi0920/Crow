from datetime import date

import pytest

from scripts.analysis.city_resale_localbank import audit, decide, evidence, replay
from scripts.analysis.city_resale_localbank_source import BASE, parse
from scripts.analysis.run_city_resale_localbank import calendar


def sample():
    return {
        date(y, m, 1): (date(y, m + 1, 10), x, d)
        for y, m, x, d in (
            (2020, 5, 100, 90),
            (2020, 8, 110, 97),
            (2021, 5, 120, 110),
            (2021, 8, 138, 113),
        )
    }


def test_migration_date_and_wrong_month():
    raw = """
    <meta name="PubDate" content="2019-03-21 14:53:00">
    2019年1-2月武汉市国民经济主要指标 发布日期：2019-03-21 14:53:00
    <img src="./W020201204523545244913.png">
    """.encode()
    url = BASE + "202001/t20200115_1526907.shtml"
    assert parse(raw, url, "2019-02")["public_by"] == "2020-12-04"
    with pytest.raises(ValueError, match="unmatched"):
        parse(raw, url, "2019-03")


def test_late_attachment_and_retrieval():
    row = {
        "published_at": "2022-12-26T14:00:00+08:00",
        "observation_month": "2022-11",
        "rmb_long_hundredths_yi": 111,
        "attachment_url": "https://example.org/2023041711362033344.xls",
        "input_available_at": "2026-12-13T08:00:00+08:00",
    }
    for clock, day in (
        ("article_only", "2022-12-26"),
        ("publication_proxy", "2023-04-17"),
        ("retrieval", "2026-12-13"),
    ):
        assert calendar([row], clock)[date(2022, 11, 1)][0] == date.fromisoformat(day)
    with pytest.raises(ValueError, match="invalid"):
        calendar([row, row], "article_only")


def test_month_endpoints_and_late_history():
    rows = sample()
    assert evidence(rows, date(2021, 9, 10), "武汉")["state"] == "stale"
    at = date(2021, 9, 11)
    info = evidence(rows, at, "武汉")
    assert (info["loan"], info["net"], info["mismatch"]) == (8, 12, True)
    assert evidence(rows, date(2021, 11, 12), "武汉")["state"] == "stale"
    rows[date(2020, 5, 1)] = (at, 100, 90)
    assert evidence(rows, at, "武汉")["state"] == "missing"
    rows[date(2021, 9, 1)] = (date(2021, 10, 5), 150, 100)
    assert evidence(rows, date(2021, 10, 12), "武汉")["state"] == "missing"


def test_scope_and_rounding():
    rows = sample()
    rows[date(2021, 8, 1)] = (date(2021, 9, 10), 132, 119)
    info = evidence(rows, date(2021, 9, 12), "武汉")
    assert info["sign"] == info["net_sign"] == 0
    assert (
        evidence(
            {date(2023, 5, 1): (date(2023, 6, 1), 111)}, date(2023, 6, 12), "北京"
        )["state"]
        == "break"
    )


def test_separate_price_and_loan_votes():
    info = {"sign": -1, "net_sign": 1, "mismatch": True}
    assert decide(2, 999, info) == {"N": 2, "B": -1, "P": -1, "L": -1, "T": 1, "D": 2}
    assert decide(2, 999, info, True)["B"] == 2
    assert decide(2, 1000, info)["B"] == 2
    assert decide(2, 999, {})["P"] == 2
    assert decide(0, 999, info)["B"] == 0


def test_only_first_action_per_report():
    def row(i, action, truth):
        return {
            "issued_on": f"2022-05-{i:02}",
            "origin": "2022-05-12",
            "reference_month": "2022-03",
            "cities": {
                "北京": {
                    "bank": {"sign": 1, "state": "ready", "month": "2022-03"},
                    "tick": 1001,
                    "forecast_sign": {
                        "N": -1,
                        "L": 1,
                        "P": 1,
                        "B": 1 if action else -1,
                    },
                    "forecast_pct": {},
                    "observed_sign": truth,
                    "observed_pct": truth,
                }
            },
        }

    rows = [row(12, False, 1), row(15, True, -1), row(16, True, 1)]
    counts = audit(rows, "北京")["counts"]
    assert (counts["first"], counts["first_net"]) == (1, -1)


def test_early_baseline_needs_no_price_but_active_evidence_does():
    w = {
        "issued_on": "2021-09-12",
        "reference_month": "2021-07",
        "cities": {"武汉": {"forecast_pct": {"U": -1, "N": -2}}},
    }
    assert replay([w], {}, {})[0]["cities"]["武汉"]["forecast_pct"]["B"] == -2
    prices = {date(2021, 7, 1): {"public_by_day": "2021-09-13"}}
    with pytest.raises(ValueError, match="future price"):
        replay([w], prices, {"武汉": sample()})
