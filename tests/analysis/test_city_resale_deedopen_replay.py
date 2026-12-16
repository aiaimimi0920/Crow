"""Independent event calendar, matched residuals and full-panel verification."""

import json
from datetime import date, timedelta
from hashlib import sha256
from math import fsum

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_fundmap_replay import LAST as PARENT
from tests.analysis.test_city_resale_fundmap_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)

LAST = "city-resale-deedopen-20261216-v1.json"
SHA = "e4f47fdecba7ab69b38e0cf0dd356b986a85943cde4e4f2bef1b53776d11b9af"


def calendar(ws, records, lag):
    table = {}
    for r in records:
        day = date.fromisoformat(r["posted"]) + timedelta(days=lag)
        dates = [w["origin"] for w in ws if w["issued_on"] > day.isoformat()]
        m = ix(r["month"]) + 12 * r["years"]
        if r["kind"] == "relief":
            path = [("C", min(t for t in dates if ix(t) + 6 >= m))]
        else:
            path = [
                (a, next(t for t in dates if ix(t) + i == m))
                for a, i in zip("PBD", (1, 6, -2), strict=True)
            ]
        for a, t in path:
            table.setdefault(t, {}).setdefault(a, {})[r["city"]] = r["kind"]
    assert sum(len(v) for x in table.values() for v in x.values()) == 60
    return table


def summary(rows, stats):
    assert stats["n"] == len(rows)
    assert stats["net"] == sum(r["net"] for r in rows)
    assert stats["flips"] == sum(r["forecast"] > 0 for r in rows)
    vs = [r["gap"] for r in rows if r["gap"] is not None]
    assert stats["matched"] == len(vs)
    assert stats["negative"] == sum(x < 0 for x in vs)
    if vs:
        assert stats["mean"] == pytest.approx(fsum(vs) / len(vs), abs=1e-9)
    else:
        assert stats["mean"] is None


def compare(g, z, labels, plan):
    for group in ("primary", "other48", "market16"):
        members = set(g["groups"][group])
        observed = z["exposure"][group]
        shared = set(members)
        for a in "PBCD":
            matched = set()
            rows = observed[a]["rows"]
            expected = []
            for w in g["windows"]:
                t = w["origin"]
                active = plan.get(t, {}).get(a, {})
                for k in sorted(members.intersection(active)):
                    r = rows[len(expected)]
                    expected.append((t, k))
                    assert r["kind"] == active[k]
                    f = {c: w["cities"][c]["forecast_pct"]["A"] for c in members}
                    assert r["forecast"] == f[k]
                    assert r["target"] == pytest.approx(labels[t, k], abs=1e-9)
                    assert r["net"] == (
                        int(labels[t, k] < 0) - int(labels[t, k] > 0) if f[k] > 0 else 0
                    )
                    pool = members.difference(active)
                    candidates = sorted(
                        (abs(f[c] - f[k]), c)
                        for c in pool
                        if f[c] * f[k] > 0 or f[c] == f[k]
                    )
                    peers = [c for _, c in candidates[:3]]
                    assert r["controls"] == peers
                    if len(peers) < 3:
                        assert r["gap"] is None
                    else:
                        value = (
                            sum(
                                (labels[t, k] - labels[t, j]) - (f[k] - f[j])
                                for j in peers
                            )
                            / 3
                        )
                        assert r["gap"] == pytest.approx(value, abs=1e-9)
                        matched.add(k)
            assert [(r["origin"], r["city"]) for r in rows] == expected
            summary(rows, observed[a]["all"])
            if a != "C":
                shared &= matched
                summary(
                    [r for r in rows if r["kind"] == "resale"], observed[a]["resale"]
                )
        for a in "PBD":
            summary(
                [r for r in observed[a]["rows"] if r["city"] in shared],
                observed[a]["common"],
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_eligibility():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = "docs/analysis/six-month/CITY_RESALE_DEEDOPEN_SOURCES_20261216.json"
    raw = (ROOT.parents[1] / source).read_bytes()
    assert sha256(raw).hexdigest() == doc["sources"][source]
    records = json.loads(raw)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        assert max(w["issued_on"] for w in g["windows"]) < min(
            r["retrieved"][:10] for r in records
        )
        z = doc["publication_proxy"][stage]
        for lag, q in ((0, z), (7, z["delay"])):
            plan = calendar(g["windows"], records, lag)
            assert q["plan"] == plan
            moves = {}
            for w in g["windows"]:
                t = w["origin"]
                for k, c in w["cities"].items():
                    if c["forecast_pct"]["A"] <= 0:
                        continue
                    a = "".join(i for i in "PBCD" if k in plan.get(t, {}).get(i, {}))
                    if a:
                        moves.setdefault(t, {})[k] = {"actions": a}
            assert q["rows"] == moves
            verify_stats(q, g, labels, moves)
            compare(g, q, labels, plan)
            if not lag:
                verify_loss(q, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
