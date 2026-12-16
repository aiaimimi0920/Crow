"""Direct PDF, clock and eligibility checks for the area turn test."""

import json
import os
from datetime import date
from decimal import Decimal
from hashlib import sha256
from math import prod
from pathlib import Path

import pytest

from scripts.analysis.city_resale_flowedge import monthly, pick
from scripts.analysis.city_resale_monthly_source import report
from scripts.analysis.run_city_resale_flowedge import AREA, AREA_SHA, ROOT
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis import test_city_resale_listgap as parent
from tests.analysis.test_city_resale_askcredit_replay import ix, sign
from tests.analysis.test_city_resale_listgap import check, interval, side


def reports():
    raw = (ROOT / AREA).read_bytes()
    assert sha256(raw).hexdigest() == AREA_SHA
    return json.loads(raw)["reports"]


@pytest.mark.skipif(not os.getenv("CROW_AREA_CACHE"), reason="requires originals")
def test_originals():
    count = 0
    for r in reports():
        if r["status"] != "matched" or not r["created"]:
            continue
        actual = report(
            Path(os.environ["CROW_AREA_CACHE"]),
            r["id"],
            {"publishDate": r["date"], "title": r["title"]},
        )
        assert actual == r
        count += 1
    assert count == 28


def test_visible_rows():
    rows = monthly(reports(), "2026-04-30")
    assert len(rows) == 28
    assert sum(len(v[2]) for v in rows.values()) == 244
    assert rows[date(2024, 11, 1)][2]["青岛"][1] == "-0.01"
    assert "扬州" not in rows[date(2022, 8, 1)][2]
    with pytest.raises(ValueError, match="availability"):
        monthly(reports(), "2026-12-15")


def test_no_gap_or_mixed_source_and_no_reuse_of_late_reports():
    m, prev, year = date(2025, 2, 1), date(2025, 1, 1), date(2024, 2, 1)
    day = date(2025, 4, 12)
    table = {
        m: (date(2025, 4, 5), "同花顺", {"北京": ("110", "10", "10")}),
        prev: (date(2025, 2, 6), "同花顺", {"北京": ("100", "15", "-1")}),
        year: (date(2024, 3, 7), "同花顺", {"北京": ("100", "2", "2")}),
    }

    def inspect():
        return pick(table, m, "北京", day, 0)

    assert inspect()["signals"] == {"A": 1, "B": 1, "C": 0, "D": 1, "P": 1, "H": 1}
    assert pick(table, m, "北京", day, 7) is None
    table.pop(year)
    assert not inspect()["signals"]["D"]
    table[prev][2]["北京"] = ("100", "0", "2")
    assert not inspect()["signals"]["P"] and inspect()["signals"]["C"] == 1
    table[prev][2]["北京"] = ("75", "0", "-1")
    assert inspect()["pair"] == "conflict" and not inspect()["signals"]["B"]
    table[prev] = (date(2025, 2, 6), "万得", table[prev][2])
    assert inspect()["pair"] == "missing"
    table.pop(prev)
    assert inspect()["pair"] == "missing"
    table[m] = (day, "同花顺", table[m][2])
    assert inspect() is None


LAST = "city-resale-flowedge-20261217-v1.json"
SHA = "74d0308fb913b8227ce12921aca68535305ea55b07b3de58e413bf4dde0efd4f"


def flags():
    cells = {}
    for r in reports():
        if not r.get("month") or not r["created"]:
            continue
        for k, (units, mom, yoy) in r["rows"].items():
            if units and Decimal(units) > 0 and mom and yoy:
                cells[ix(r["month"]), k] = (r["vendor"], units, mom[:-1], yoy[:-1])

    def match(a, b, p):
        expected = [x * (1 + v / 100) for x in interval(a) for v in interval(p)]
        return not side(expected, interval(b))

    result = {}
    for (m, k), (source, x, u, y) in cells.items():
        prev = cells.get((m - 1, k))
        old = cells.get((m - 12, k))
        pair = bool(prev and prev[0] == source and match(prev[1], x, u))
        annual = side(interval(y))
        year = bool(
            old
            and old[0] == source
            and match(old[1], x, y)
            and annual
            and side(interval(x), interval(old[1])) == annual
        )
        a = annual if side(interval(u)) == annual else 0
        b = a if pair else 0
        last = side(interval(prev[3])) if pair else 0
        p = b if b == -last else 0
        result[m + 2, k] = (
            pair,
            year,
            {
                "A": a,
                "B": b,
                "C": b if b == last else 0,
                "P": p,
                "D": p if year else 0,
                "H": p,
            },
        )
    return result


def verify(q, seq, values, truth, prices, info):
    available = {(t, k): info[ix(t), k] for t, k in values if (ix(t), k) in info}
    flags_by_key = {j: r[2] for j, r in available.items()}
    ledger = [{**r, "sides": r["signals"]} for r in q["ledger"]]
    check({**q, "ledger": ledger}, seq, values, truth, flags_by_key)
    for tag, ts in (("all", seq), ("recent", seq[-70:])):
        sets = {
            "all": {j for j in values if j[0] >= ts[0]},
            "month": set(available),
            "pair": {j for j, r in available.items() if r[0]},
            "year": {j for j, r in available.items() if r[0] and r[1]},
        }
        for name, rows in sets.items():
            wrong = {j for j in rows if sign(values[j]["joint"]) * sign(truth[j]) < 0}
            count = 0
            for t, k in wrong:
                d = sign(values[t, k]["joint"])
                adjusted = prod(
                    prices[ix(t) + i][k] + Decimal(d) / 2 for i in range(1, 7)
                )
                count += d * (adjusted - 10**18) < 0
            assert q[tag]["coverage"][name] == {
                "n": len(rows),
                "opposite": len(wrong),
                "robust": count,
            }


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_full_denominator():
    doc = audit.load(LAST, SHA)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert doc["inputs"][parent.LAST] == parent.SHA
    info = flags()

    def read(name):
        return audit.load(name, doc["inputs"][name])["publication_proxy"]

    panel, dates, prices = audit.context(doc)
    _, fs = audit.plans(panel, read(audit.LAYER))
    base, mirror, span, prior = map(
        read, (audit.BASE, audit.MIRROR, audit.SPAN, audit.JOINT)
    )
    for s, g in panel.items():
        truth = audit.outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        for group in audit.GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = audit.cap_values(keys, seq, s, group, fs, mirror, span)
            audit.references(values, base[s][group], {"fold": "D"})
            audit.verify_ledger(
                prior[s][group], seq, keys, issued, values, truth, audit.calendar()
            )
            verify(doc["publication_proxy"][s][group], seq, values, truth, prices, info)
