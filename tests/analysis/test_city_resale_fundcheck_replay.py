"""Independently join the volume and balance vintages, then enumerate warning months."""

from itertools import combinations

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context
from tests.analysis.test_city_resale_gjshift_replay import ROOT, load, verify_stats
from tests.analysis.test_city_resale_ninebreadth_replay import (
    rebuild,
    reports,
    sign,
    weekly,
)
from tests.analysis.test_city_resale_provident_replay import LAST as PARENT
from tests.analysis.test_city_resale_provident_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_provident_replay import books, reconstruct

LAST = "city-resale-fundcheck-20261216-v1.json"
SHA = "84d84bb0dbd6d4fd59a4f43be8cd80153bd6719c69f901a2147d4c7dcec6224d"


def enumerate_months(rows):
    eligible = [r["net"] for r in rows.values() if r["available"]]
    chosen = [r["net"] for r in rows.values() if r["selected"]]
    net = sum(chosen)
    totals = [sum(v) for v in combinations(eligible, len(chosen))]
    return {
        "net": net,
        "vs_volume": -sum(r["net"] for r in rows.values() if not r["selected"]),
        "drop_best": net - max(0, max(chosen, default=0)),
        "outside": net
        - sum(
            r["net"]
            for t, r in rows.items()
            if r["selected"] and "2021-01" <= t[:7] < "2021-12"
        ),
        "confirmed": sum(r["net"] for r in rows.values() if r["confirmed"]),
        "eligible": len(eligible),
        "timing": {
            "n": len(chosen),
            "net": net,
            "drop": net - max(chosen, default=0),
            "total": len(totals),
            "at_least": sum(v >= net for v in totals),
        },
    }


def compare(g, z, labels, waves, ratios):
    moves = {}
    groups = ("primary", "other48", "market16")
    ledger = {k: {} for k in groups}
    for w in g["windows"]:
        t = w["origin"]
        if t not in waves:
            continue
        v, f = waves[t], ratios[t]
        volume = "B" in v["actions"]
        weak = bool(f and f["votes"]["P"] < 0)
        rules = {
            "P": volume and weak,
            "B": volume and f and f["votes"]["B"] < 0,
            "C": v["price"] and weak,
            "D": volume,
        }
        flags = "".join(k for k in "PBCD" if rules[k])
        bull = {k for k, c in w["cities"].items() if c["forecast_pct"]["A"] > 0}
        if flags and bull:
            moves[t] = {k: {"actions": flags} for k in bull}
        if volume:
            for k in groups:
                cities = bull.intersection(g["groups"][k])
                ledger[k][t] = {
                    "source": v["source"],
                    "available": bool(f and f["change"] is not None),
                    "selected": weak,
                    "confirmed": weak and f["loan"] < 0 and f["fixed"] < 0,
                    "count": len(cities),
                    "net": sum(sign(-labels[t, c]) for c in cities),
                }
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)
    for k, months in ledger.items():
        audit = z["signal"][k]["support"]
        assert months == audit["months"]
        for src in ("boc", "nine", "later", "all"):
            rows = {t: r for t, r in months.items() if src in ("all", r["source"])}
            assert enumerate_months(rows) == audit[src]
        assert z["checks"][k + "_support"] == all(
            audit["all"][a] > 0 for a in ("drop_best", "outside", "confirmed")
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_fundcheck():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    records = books(doc)
    valid = weekly(doc)
    items = reports(doc, "PULSE") + reports(doc, "CLOSE")
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        _, labels, waves = rebuild(g, stage, valid, items, dates, prices)
        current = doc["publication_proxy"][stage]
        for days, z in ((0, current), (7, current["delay"])):
            ratios = {
                w["origin"]: reconstruct(records, w, days)["厦门"] for w in g["windows"]
            }
            compare(g, z, labels, waves, ratios)
        assert not current["checks"]["new_period"]
    assert doc["post_hoc"] and not doc["independent_city_verified"]
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
