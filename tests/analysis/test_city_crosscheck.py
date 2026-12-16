from datetime import date
from decimal import Decimal
from itertools import product

import pytest

from scripts.analysis import run_city_crosscheck
from scripts.analysis.city_crosscheck import (
    Reports,
    decide,
    mark_starts,
    project,
    summary,
)
from scripts.analysis.city_equity_source import Quotes
from scripts.analysis.run_city_crosscheck import check_reports
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months


def test_output_required_and_existing_receipt_is_preserved(monkeypatch, tmp_path):
    dest = tmp_path / "receipt.json"
    monkeypatch.setattr("sys.argv", ["run_city_crosscheck"])
    with pytest.raises(SystemExit):
        run_city_crosscheck.main()
    monkeypatch.setattr("sys.argv", ["run_city_crosscheck", "--output", str(dest)])
    monkeypatch.setattr(run_city_crosscheck, "safe_output", type(dest))
    monkeypatch.setattr(
        run_city_crosscheck, "build", lambda: {"passed": False, "checks": {}}
    )
    run_city_crosscheck.main()
    original = dest.read_bytes()
    with pytest.raises(FileExistsError):
        run_city_crosscheck.main()
    assert dest.read_bytes() == original


def fixture():
    anchor, stop, issued = date(2021, 7, 30), date(2021, 9, 10), date(2021, 9, 12)
    dates = (anchor, stop, date(2021, 9, 13))
    daily = {d: (Decimal(x), Decimal(100)) for d, x in zip(dates, (100, 95, 105))}
    quotes = Quotes(dates, daily, {anchor: daily[anchor]}, issued)
    c, m = {}, {}
    for i in range(7):
        month = date(2021, 2 + i, 1)
        day = add_months(month, 1).replace(day=12)
        c[month] = day, {}
        m[month] = day, (-10 if 3 <= i <= 5 else 50 if i == 6 else 0), 2
    w = {
        "origin": str(issued),
        "issued_on": str(issued),
        "reference_month": "2021-07",
        "target_month": "2022-03",
        "cities": {"北京": {"forecast_pct": {"U": -1, "A": 0.5, "F": -1}}},
    }
    return w, Reports(c, m, quotes)


def test_same_day_finance_and_later_quotes_excluded_without_target_keys():
    w, reports = fixture()
    before = project(w, "initial", reports)
    info = before["reports"]
    assert info["through"] == "2021-09-11"
    assert info["credit"]["sign"] == 0 and not info["newer"]
    assert info["money"]["sign"] == -1 and info["money"]["month"] == "2021-07"
    assert info["equity"]["stop"] == "2021-09-10"
    v = before["cities"]["北京"]
    assert v["veto"] and v["forecast_sign"]["N"] == 1
    assert "observed_pct" not in v
    later = reports.before(date(2021, 9, 13), "2021-07")
    assert later["newer"] and later["money"]["sign"] == 1
    reports.money[date(2021, 8, 1)] = date(2021, 9, 11), 50, 2
    with pytest.raises(ValueError, match="PBC month"):
        project(w, "initial", reports)


def test_stale_origins_reserved_cities_and_mismatched_snapshot_rejected():
    w, reports = fixture()
    with pytest.raises(ValueError, match="calendar"):
        project(w, "revision", reports)
    w["cities"][HOLDOUT_CITIES[0]] = {}
    with pytest.raises(ValueError, match="city"):
        project(w, "initial", reports)
    meta = {
        "observation_month": "2020-04",
        "published_at": "2020-05-10",
        "source_url": "pbc",
        "snapshot_sha256": "hash",
    }
    check_reports([meta] * 202, [meta] * 185)
    with pytest.raises(ValueError, match="PBC reports"):
        check_reports(
            [meta] * 202, [meta] * 184 + [dict(meta, snapshot_sha256="other")]
        )


@pytest.mark.parametrize("s", [-1, 1])
def test_one_bank_report_is_one_opinion_and_cannot_change_an_uncontested_call(s):
    orig = {"U": -s, "A": s / 2, "F": -s}
    for c, m, e, newer in product((-1, 0, 1), (-1, 0, 1), (-1, 0, 1), (False, True)):
        result = decide(orig, c, m, e, newer)
        bank = (c, m)
        veto = -s in bank and s not in bank and e == -s
        assert result["veto"] == veto
        d = result["forecast_sign"]
        assert (d["V"] == -s) == veto
        assert (d["N"] == -s) == (newer and veto)
        assert (d["B"] == -s) == ((c, m, e).count(-s) >= 2)
        for u in (-s, 0, s):
            no = decide(dict.fromkeys("UFA", u), c, m, e, newer)
            assert not no["veto"] and set(no["forecast_sign"].values()) == {u}
    with pytest.raises(ValueError, match="breadth"):
        decide(dict(orig, A=s), 0, 0, 0, False)


def test_episode_start_does_not_reset_at_period_boundary_or_move_between_cities():
    rows = []
    for i in range(25):
        s = 1 if i < 3 else -1
        cities = {}
        for k in (0, 1):
            e = -s if i != 4 and i >= k else 0
            c = decide({"U": -s, "A": s / 2, "F": -s}, -s, 0, e, True)
            cities[k] = dict(c, observed_pct=-s, observed_sign=-s)
        rows.append(
            {
                "origin": str(add_months(date(2019, 1, 12), i)),
                "reports": {"newer": True},
                "cities": cities,
            }
        )
    mark_starts(rows)
    stats = summary(rows[1:])
    v = stats["vetoes"]["total"]
    assert v["veto_months"] == 23 and v["all"]["gained"] == 46
    assert v["starts"]["gained"] == 5
    assert stats["n"] == 48
    with pytest.raises(ValueError, match="calendar"):
        mark_starts(rows[:3] + rows[4:])
