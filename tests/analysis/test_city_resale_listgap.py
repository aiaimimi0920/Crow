"""Verify the two monthly publications and rebuild all scores on original price rows."""

import csv
import os
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from math import fsum
from pathlib import Path

import pytest

from scripts.analysis.city_resale_listgap import decisions, gap, load, signal
from scripts.analysis.city_resale_listgap_source import extract, narrative
from scripts.analysis.run_city_resale_listgap import FACTS, FACTS_SHA, ROOT
from tests.analysis import test_city_resale_askwindow as audit
from tests.analysis.test_city_resale_askcredit_replay import sign

RAW = (ROOT / FACTS).read_bytes()


def test_same_month_published_pairs():
    assert sha256(RAW).hexdigest() == FACTS_SHA
    pairs = load(RAW, "2026-04-30")
    assert len(pairs) == 71
    assert len({m for m, k in pairs}) == 9
    assert sum(r["kind"] == "text" for r in pairs.values()) == 8
    assert (
        sum("." in r["mom"] + r["yoy"] for r in pairs.values() if r["kind"] == "table")
        == 6
    )
    for key, expected in [
        ((date(2025, 2, 1), "南京"), "0.4"),
        ((date(2025, 5, 1), "成都"), "-0.1"),
    ]:
        assert pairs[key]["yoy"] == expected
    with pytest.raises(ValueError, match="available time"):
        load(RAW, "2026-12-16")
    with pytest.raises(ValueError):
        load(RAW.replace(b"0.4,", b"0.4%,", 1), "2026-04-30")
    with pytest.raises(ValueError):
        narrative("8月北京二手房成交面积环比增长9%，同比增长9%", "2025-08")


def test_intervals_and_availability():
    assert gap((0, 1), (1, 2)) == 0
    old = {"kind": "table", "area": "100", "units": "5.00", "public_by": "2025-02-25"}
    new = {
        "kind": "table",
        "area": "110",
        "units": "5.20",
        "stock_yoy": "2",
        "mom": "10",
        "yoy": "5",
        "month": "2025-02",
        "public_by": "2025-04-05",
    }
    assert signal(new, old)[0]["P"] == 1
    assert signal({**new, "yoy": "2"}, old)[0]["P"] == 0
    assert signal({**new, "area": "99"}, old)[1] == "area_conflict"
    assert "M" not in signal(new, None)[0]
    assert signal(new, {**old, "kind": "text", "area": ""})[0]["T"] == 0
    t = "2025-04-12"
    tape = [(t, "2025-04-16", {"北京": {"joint": -1}})]
    rows = {(date(2025, 1, 1), "北京"): old, (date(2025, 2, 1), "北京"): new}
    (entry,) = decisions(rows, tape)
    assert "P" in entry["moves"] and not entry["delayed"]
    new["public_by"] = t
    assert not decisions(rows, tape)


@pytest.mark.skipif(
    not (os.getenv("CROW_LIST_CACHE") and os.getenv("CROW_AREA_CACHE")),
    reason="needs original PDF snapshots",
)
def test_dated_originals():
    assert (
        extract(
            Path(os.environ["CROW_LIST_CACHE"]), Path(os.environ["CROW_AREA_CACHE"])
        )
        == RAW.decode()
    )
    assert {r["city"] for r in csv.DictReader(RAW.decode().splitlines())} == {
        "北京",
        "深圳",
        "南京",
        "杭州",
        "青岛",
        "成都",
        "厦门",
        "扬州",
        "南宁",
    }


LAST = "city-resale-listgap-20261217-v1.json"
SHA = "43465642c686346a9d8cee1afd2d806381aa3357d1b0970e9e8f3b2562bd4d1e"


def interval(s):
    unit = Decimal(1).scaleb(Decimal(s).as_tuple().exponent) / 2
    return Decimal(s) - unit, Decimal(s) + unit


def side(a, b=(0, 0)):
    return int(min(a) > max(b)) - int(max(a) < min(b))


def independent():
    rows = {
        (r["month"], r["city"]): r for r in csv.DictReader(RAW.decode().splitlines())
    }
    result = {}
    for (month, k), r in rows.items():
        y, m = divmod(2025 * 12 + int(month[-2:]) + 1, 12)
        t = str(date(y, m + 1, 12))
        assert r["public_by"] < t
        a, b, c = [interval(r[key]) for key in ("mom", "yoy", "stock_yoy")]
        mom = side(a)
        annual = side(b, c)
        codes = {
            "V": side(b),
            "Y": annual,
            "L": -side(c),
            "F": mom if mom == side(b) else 0,
        }
        old = rows.get(
            (str(date.fromisoformat(month + "-01") - timedelta(days=1))[:7], k)
        )
        if old:
            tables = old["kind"] == r["kind"] == "table"
            if tables:
                predicted = [
                    x * (1 + p / 100) for x in interval(old["area"]) for p in a
                ]
                if side(predicted, interval(r["area"])):
                    result[t, k] = codes
                    continue
            possible = [
                x * (1 + p / 100) - y
                for x in interval(old["units"])
                for p in a
                for y in interval(r["units"])
            ]
            m = side(possible)
            both = mom if mom == annual == m else 0
            codes.update(M=m, P=both, H=both, T=both if tables else 0)
        result[t, k] = codes
    return result


def check(q, seq, values, truth, flags):
    records = {(r["origin"], r["city"]): r for r in q["ledger"]}
    assert len(records) == len(q["ledger"])
    assert records.keys() == flags.keys() & values.keys()
    for key, r in records.items():
        assert r["sides"] == flags[key]
        assert r["base"] == values[key]["joint"]
        assert r["target"] == pytest.approx(truth[key], abs=1e-10)
    for tag, ts in (("all", seq), ("recent", seq[-70:])):
        sample = {j: v["joint"] for j, v in values.items() if j[0] >= ts[0]}
        assert len(sample) == q[tag]["n"]
        for arm, z in q[tag]["arms"].items():
            moved = {
                j
                for j in records.keys() & sample.keys()
                if flags[j].get(arm, 0) * sign(sample[j]) < 0
            }
            updated = sample.copy()
            for j in moved:
                updated[j] /= 2 if arm == "H" else -2
            assert z["moves"] == len(moved)
            assert z["hits"] == sum(
                sign(x) == sign(truth[j]) for j, x in updated.items()
            )
            assert z["coverage"] == sum(bool(sign(x)) for x in updated.values())
            mae = fsum(abs(x - truth[j]) for j, x in updated.items()) / len(sample)
            assert z["mae"] == pytest.approx(mae, abs=1e-10)
            gain = {
                j: 0 if arm == "H" else -sign(truth[j]) * sign(sample[j]) for j in moved
            }
            assert z["net"] == sum(gain.values())
            assert z["drop_city"] == min(
                sum(n for j, n in gain.items() if j[1] != k)
                for k in {j[1] for j in moved} | {None}
            )
            assert z["drop_six"] == min(
                sum(n for j, n in gain.items() if j[0] not in ts[i : i + 6])
                for i in range(len(ts) - 5)
            )
            assert z["delayed_net"] == z["net"]


@pytest.mark.skipif(
    not (audit.OUTPUT / LAST).exists(), reason="requires sealed receipt"
)
def test_scores():
    doc = audit.load(LAST, SHA)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert doc["inputs"][audit.LAST] == audit.SHA
    flags = independent()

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
            check(doc["publication_proxy"][s][group], seq, values, truth, flags)
