"""Rebuild first issues, check quarter reconciliations, then verify every forecast."""

import json
from datetime import date, timedelta
from hashlib import sha256

import pytest

from tests.analysis.test_city_resale_broker_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
    verify_stats,
)
from tests.analysis.test_city_resale_brokerlead_replay import LAST as PARENT
from tests.analysis.test_city_resale_brokerlead_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fundsign_replay import LAST as REGISTER
from tests.analysis.test_city_resale_fundsign_replay import SHA as REG_SHA
from tests.analysis.test_city_resale_fundsign_replay import registrations

LAST = "city-resale-gtv-20261216-v1.json"
SHA = "a06e3d152a78b0f852d74e730f773a0e25c09ec7b1d3e615393475d912af1caa"


def sheet(doc):
    name = "docs/analysis/six-month/CITY_RESALE_GTV_SOURCES_20261216.json"
    raw = (ROOT.parents[1] / name).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][name]
    data = json.loads(raw)
    assert len(data["quarters"]) == 16 and len(data["local"]) == 7
    for q, r in data["quarters"].items():
        assert r["listed"][:10].replace("-", "") == r["url"].split("/")[-1][:8]
        assert int(q[-1]) in (1, 2, 3, 4)
        v = r["values"]
        for i in (0, 1):
            total = v["lianjia"][i] + v["network"][i]
            if not i:
                assert abs(total - v["existing"][0]) <= 1
            else:
                assert sign(v["existing"][0] - total) == sign(v["existing"][1])
    return data


def comparison(doc, data):
    assert doc["inputs"][REGISTER] == REG_SHA
    book = registrations(load(REGISTER, REG_SHA))
    for q, r in data["local"].items():
        start = ix(q[:4] + "-01") + 3 * (int(q[-1]) - 1)

        def totals(m, listed=r["listed"]):
            values = [
                [
                    (t, x)
                    for t, z in book.items()
                    if t < listed
                    for j, x in enumerate(z["units"], 1)
                    if x and ix(t) - j == m + i
                ]
                for i in range(3)
            ]
            if not all(values):
                return None, None
            return max(min(t for t, x in v) for v in values), [
                sum(f(x[index] for t, x in v) for v in values)
                for index, f in enumerate((min, max))
            ]

        first, a = totals(start)
        _, b = totals(start - 12)
        n = r["cities"]["北京"]["units"]
        assert doc["comparison"][q] == {
            "first": first,
            "units": a,
            "prior": b,
            "vote": (1 if min(a) > max(b) else -1 if max(a) < min(b) else 0)
            if a and b
            else None,
            "difference": sorted(n - x for x in a) if a and n else None,
        }


def replay(g, z, labels, data, days):
    news = {}
    moves = {}
    expected = {k: {} for k in ("primary", "other48", "market16")}

    def emit(d, q, arm, k, s):
        seen = str(date.fromisoformat(d[:10]) + timedelta(days=days))
        w = next(w for w in g["windows"] if w["issued_on"] > seen)
        t = w["origin"]
        news.setdefault(t, []).append([seen, q, arm, k, s])
        for city, c in w["cities"].items():
            if k not in (city, None) or c["forecast_pct"]["A"] * s >= 0:
                continue
            row = moves.setdefault(t, {}).setdefault(city, {"actions": ""})
            row["actions"] += arm
        return t

    for q, r in data["quarters"].items():
        a = r["values"]
        signs = {sign(a[k][0] - a[k][1]) for k in ("lianjia", "network")}
        both = signs.pop() if len(signs) == 1 else 0
        total = sign(a["existing"][1])
        if q in data["local"]:
            local = data["local"][q]
            for k, value in local["cities"].items():
                s = sign(value["yoy"])
                emit(
                    max(r["listed"], local["listed"]), q, "P", k, s if s == both else 0
                )
                emit(local["listed"], q, "B", k, s)
        emit(r["listed"], q, "C", None, both)
        t = emit(r["listed"], q, "D", None, total)
        for group, rows in expected.items():
            cities = [
                k
                for k in g["groups"][group]
                if "D" in moves.get(t, {}).get(k, {}).get("actions", "")
            ]
            rows[q] = {
                "origin": t,
                "split": not both,
                "n": len(cities),
                "net": sum(sign(total * labels[t, k]) for k in cities),
            }
    assert {t: sorted(rows) for t, rows in news.items()} == z["news"]
    for k, reports in expected.items():
        assert reports == z["signal"][k]["reports"]
    assert moves == z["rows"]
    verify_stats(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_gtv():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    data = sheet(doc)
    comparison(doc, data)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        current = doc["publication_proxy"][stage]
        assert (
            max(w["issued_on"] for w in g["windows"]) < doc["first_gtv_retrieval"][:10]
        )
        for delay, z in ((0, current), (7, current["delay"])):
            replay(g, z, labels, data, delay)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
