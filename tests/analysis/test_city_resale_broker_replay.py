"""Reproduce the two-company contrast independently with exact daily fractions."""

import json
from datetime import date
from fractions import Fraction
from hashlib import sha256
from statistics import mean

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_fundcheck_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundcheck_replay import SHA as PARENT_SHA

LAST = "city-resale-broker-20261216-v1.json"
SHA = "4bdfb285103fe36a6a938c217369ec1ae1c1c50a12f2337b754d5485089a7436"
FIRST = {"北京", "杭州", "南京", "南昌", "无锡", "太原"}
REST = {"天津", "武汉", "郑州", "成都", "南宁", "青岛", "长沙"}


def sign(x):
    return int(x > 0) - int(x < 0)


def sheet(doc, key):
    path = f"docs/analysis/six-month/CITY_RESALE_{key}_SOURCES_20261216.json"
    data = (ROOT.parents[1] / path).read_bytes()
    assert sha256(data).hexdigest() == doc["sources"][path]
    return json.loads(data)


def votes(calendar, prices, day, delay):
    at = date.fromisoformat(day)
    ds = [
        d
        for d in calendar
        if d > "2018-08-30" and (at - date.fromisoformat(d)).days > delay
    ][-21:]
    if len(ds) < 21 or not all(p.keys() >= set(ds) for p in prices):
        return None
    a, b = [[p[d] for d in ds] for p in prices]

    def margins(peer):
        return [sum(sign(a[j] - peer[j]) for j in range(i, i + 7)) for i in [0, 7, 14]]

    return {
        "start": ds[0],
        "last": ds[-1],
        "own": margins([1] * 21),
        "relative": margins(b),
    }


def peers(w, g, labels):
    t = w["origin"]
    forecast = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
    assert FIRST | REST <= forecast.keys()
    matches = {}
    for k in FIRST:
        names = next(
            set(g["groups"][key])
            for key in ("market16", "joint")
            if k in g["groups"][key]
        )
        eligible = [
            j
            for j in names - FIRST - REST
            if sign(forecast[k]) == sign(forecast[j]) != 0
        ]
        controls = sorted(eligible, key=lambda j: (abs(forecast[k] - forecast[j]), j))[
            :3
        ]
        if len(controls) != 3:
            continue
        dist = [labels[t, k] - labels[t, j] for j in controls]
        gaps = [
            mean(dist),
            mean(dist) - forecast[k] + mean(forecast[j] for j in controls),
            sign(labels[t, k]) - mean(sign(labels[t, j]) for j in controls),
        ]
        matches[k] = {"peers": controls, "gap": gaps}
    return matches


def check_shifts(geo, quotes, matched):
    for period, start in (("all", "2018"), ("late", "2022")):
        dates = [d for d in quotes if d >= start]
        n = len(dates)
        signs = [sign(sum(quotes[t]["relative"])) if quotes[t] else None for t in dates]
        for tag, group in (
            ("leaders", FIRST),
            ("beijing", {"北京"}),
            ("others", FIRST - {"北京"}),
        ):
            r = geo["comparison"][period][tag]
            assert r["total"] == n
            for col in range(3):
                differences = {}
                for i, t in enumerate(dates):
                    keys = group.intersection(matched[t])
                    if keys:
                        differences[i] = mean(matched[t][k]["gap"][col] for k in keys)
                shifted = []
                for step in range(n):
                    sample = [
                        s * differences[(i - step) % n]
                        for i, s in enumerate(signs)
                        if s is not None and (i - step) % n in differences
                    ]
                    if not step:
                        assert len(sample) == r["n"]
                    shifted.append(mean(sample))
                assert r["mean"][col] == pytest.approx(shifted[0], abs=1e-10)
                assert r["at_least"][col] == sum(
                    x >= shifted[0] - 1e-12 for x in shifted
                )


def replay(g, z, prices, labels, calendar, equities, delay):
    geo = z["geography"]
    moves, quotes, matched = {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        info = votes(calendar, equities, w["issued_on"], delay)
        if info or quotes:
            quotes[t] = info
            matched[t] = peers(w, g, labels)
            assert geo["matches"][t].keys() == matched[t].keys()
            for k, r in matched[t].items():
                assert r["peers"] == geo["matches"][t][k]["peers"]
                assert r["gap"] == pytest.approx(geo["matches"][t][k]["gap"], abs=1e-10)
        if not info:
            continue
        target = sign(sum(info["relative"]))
        if target == 0 or sign(info["relative"][2]) != target:
            continue
        for k, c in w["cities"].items():
            if sign(c["forecast_pct"]["A"]) != -target:
                continue
            if sign(prices[ix(w["reference_month"])][k] - 1000) != target:
                continue
            if sign(sum(info["own"])) == target:
                action = "PBC" if k in FIRST else "C" if k in REST else "D"
            elif k in FIRST:
                action = "B"
            else:
                continue
            moves.setdefault(t, {})[k] = {"actions": action}
    assert quotes == geo["quotes"]
    assert moves == z["rows"]
    check_shifts(geo, quotes, matched)
    verify_stats(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_broker():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    calendar = sheet(doc, "CITYBANK")["days"]
    data = sheet(doc, "BROKER")
    equities = [
        {d: Fraction(c, o) for d, (o, c) in data[s]["cents"].items()}
        for s in ("sz000560", "sz002285")
    ]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        assert all(
            w["issued_on"] < doc["first_broker_retrieval"][:10] for w in g["windows"]
        )
        for delay, z in ((0, current), (7, current["delay"])):
            replay(g, z, prices, labels, calendar, equities, delay)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
