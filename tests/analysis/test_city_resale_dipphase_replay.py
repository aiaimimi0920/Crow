"""Refit by augmented least squares with integer month indices and independent labels."""

from math import prod, sqrt

import numpy as np
import pytest

from tests.analysis.test_city_resale_diprecover_replay import LAST as PARENT
from tests.analysis.test_city_resale_diprecover_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_gtv_replay import ROOT, context, ix, load
from tests.analysis.test_city_resale_landentry_replay import check_stats

LAST = "city-resale-dipphase-20261216-v1.json"
SHA = "833a5511035122e9d94fb8560bd9928e5ff3e2df66886a6507ea21c7ee29dcb1"


def vector(prices, m, k, group):
    peer = set(group) - {k}
    n = len(peer)
    today = sum(prices[m][j] > 1000 for j in peer)
    change = sum(prices[m - 1][j] > 1000 for j in peer)
    v = [prices[m - i][k] - 1000 for i in range(6)]
    return [
        1,
        v[0] / 5,
        v[1] / 5,
        sum(v[1:4]) / 15,
        sum(map(abs, v[1:])) / 25,
        (sum(prices[m][j] for j in peer) - n * 1000) / (5 * n),
        today / n,
        (today - change) / n,
    ]


def check_fits(g, stage, dates, prices, z):
    keys = set(g["groups"]["joint"] + g["groups"]["market16"])
    lag = 2 if stage == "initial" else 1
    complete = {
        m
        for m in prices
        if all(keys <= prices.get(u, {}).keys() for u in range(m - 5, m + 1))
    }
    for group, by_month in z["fits"].items():
        donors = g["groups"][group]
        sample = []
        for u in sorted(complete):
            if u >= max(map(ix, by_month)):
                continue
            assert max(dates[j] for j in range(u - 5, u + 1)) == dates[u]
            for k in donors:
                if prices[u][k] < 1000:
                    sample.append((u, k, vector(prices, u, k, donors)))
        for month, models in by_month.items():
            m = ix(month)
            for a, r in models.items():
                horizon = lag + 6 if a == "C" else 1
                rows = [(u, k, x) for u, k, x in sample if u + horizon <= m]
                periods = {u for u, k, x in rows}
                if len(rows) < 60 or len(periods) < 12:
                    assert r is None
                    continue
                assert (len(rows), len(periods), max(periods)) == (
                    r["n"],
                    r["months"],
                    ix(r["last"]),
                )
                assert max(dates[u + horizon] for u in periods) <= dates[m]
                y = []
                for u, k, _ in rows:
                    if a == "P":
                        y.append(prices[u][k] * prices[u + 1][k] > 1000000)
                    elif a == "B":
                        y.append(prices[u + 1][k] > 1000)
                    else:
                        y.append(
                            prod(
                                prices[j][k]
                                for j in range(u + lag + 1, u + horizon + 1)
                            )
                            > 1000**6
                        )
                design = np.vstack(([x for _, _, x in rows], np.eye(8)[1:] * sqrt(8)))
                params = np.linalg.lstsq(design, np.r_[y, np.zeros(7)], rcond=None)[0]
                assert params == pytest.approx(r["beta"], abs=1e-10)
                assert np.mean(y) == pytest.approx(r["base"])
    return complete


def rank_metric(p, y):
    n = sum(y)
    if n == 0 or n == len(y):
        return None
    rank = sum(
        1 + sum(v < x for v in p) + (p.count(x) - 1) / 2
        for x, hit in zip(p, y, strict=True)
        if hit
    )
    return pytest.approx((rank - n * (n + 1) / 2) / (n * (len(y) - n)))


def check_report(rows, z):
    for a in "PBCD":
        selected = sorted(
            [r for r in rows if a in r["actions"]], key=lambda r: r["origin"]
        )
        check_stats(selected, z["audit"][a])
        if "all" in z:
            for tag in ("all", "recent"):
                v = [
                    r for r in selected if tag == "all" or r["origin"][:7] >= "2020-07"
                ]
                s = z[tag]["scores"]
                assert s[a]["coverage"] == s["R"]["coverage"]
                assert s[a]["hits"] - s["R"]["hits"] == sum(r["net"] for r in v)
                assert s[a]["mae"] - s["R"]["mae"] == pytest.approx(
                    sum(r["delta"] for r in v) / z[tag]["n"], abs=1e-9
                )
        if a == "D":
            continue
        data = [r for r in rows if a in r["models"]]
        q = z["quality"][a]
        assert q["n"] == len(data)
        y = [r["truth"][a] for r in data]
        p = [r["models"][a]["prob"] for r in data]
        assert q["actual"] == sum(y) and q["captured"] == sum(
            r["truth"][a] for r in selected
        )
        assert q["auc"] == rank_metric(p, y)
        assert (q["low"], q["high"]) == (min(p, default=None), max(p, default=None))
        for k in ("prob", "base"):
            assert q[k] == pytest.approx(
                np.mean([(r["truth"][a] - r["models"][a][k]) ** 2 for r in data])
            )
    common = [r for r in rows if set(r["models"]) == set("PBC")]
    q = z["quality"]["paired"]
    assert q["n"] == len(common)
    for k in ("P", "B", "C", "tick"):
        p = [r["x"][1] if k == "tick" else r["models"][k]["prob"] for r in common]
        assert q[k] == rank_metric(p, [r["net"] > 0 for r in common])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_dipphase():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    source = load(PARENT, PARENT_SHA)
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        complete = check_fits(g, stage, dates, prices, z)
        pooled = []
        for key in ("primary", "other48", "market16"):
            group = "market16" if key == "other48" else "other48"
            ref = source["publication_proxy"][stage][key]
            assert not set(g["groups"][key]) & set(g["groups"][group])
            for q, r in zip(ref["ledger"], z[key]["ledger"], strict=True):
                for field in (
                    "city",
                    "origin",
                    "issued",
                    "month",
                    "net",
                    "delta",
                    "adverse",
                    "prior",
                ):
                    assert r[field] == q[field]
                m, k = ix(r["month"]), r["city"]
                assert dates[m] <= r["issued"] < dates[m + 1]
                assert r["truth"] == {
                    "P": prices[m][k] < 1000
                    and prices[m][k] * prices[m + 1][k] > 1000000,
                    "B": prices[m + 1][k] > 1000,
                    "C": r["net"] > 0,
                }
                if prices[m][k] >= 1000 or m not in complete:
                    assert not r["models"] and not r["actions"] and r["x"] is None
                    continue
                v = vector(prices, m, k, g["groups"][group])
                assert r["x"] == pytest.approx(v)
                flags = ""
                for a, info in z["fits"][group][r["month"]].items():
                    if info is None:
                        assert a not in r["models"]
                        continue
                    p = np.clip(np.dot(v, info["beta"]), 0, 1)
                    assert r["models"][a] == pytest.approx(
                        {"prob": p, "base": info["base"]}, abs=1e-10
                    )
                    if p > 0.5:
                        flags += a
                assert r["actions"] == flags + ("D" if set("PC") <= set(flags) else "")
            check_report(z[key]["ledger"], z[key])
            pooled.extend(z[key]["ledger"])
        check_report(pooled, z["pooled"])
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
