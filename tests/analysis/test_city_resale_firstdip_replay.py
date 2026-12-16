"""Independent settlement, consensus and exclusion paths from the original tables."""

from collections import Counter
from math import prod
from statistics import median

import pytest

from tests.analysis.test_city_resale_depositcurve_replay import extend
from tests.analysis.test_city_resale_driftfront_replay import LAST as PARENT
from tests.analysis.test_city_resale_driftfront_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-firstdip-20261216-v1.json"
SHA = "299119b0bd6786d4eb836e2a9f0615785e771d3c6dff52b009bae39b8c3f900c"


def adjusted(values, shift):
    return prod(v * 2 + shift for v in values) - 2000 ** len(values)


def trace(r):
    return {
        "halves": [sign(prod(q) - 10**9) for q in (r[:3], r[3:])],
        "robust": adjusted(r, -1) > 0,
        "drop_one": adjusted(sorted(r)[:5], -1) > 0,
    }


def derive(g, dates, prices, lag):
    donors = set(g["groups"]["donors"]) - {"兰州"}
    keys = set(g["groups"]["joint"] + g["groups"]["market16"])
    labels, rows, control = {}, {}, {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        a = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        for k in a:
            labels[t, k] = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
        if t < "2013-05" or not all(
            keys <= prices[j].keys() for j in range(m - 3, m + 1)
        ):
            continue
        assert all(dates[j] <= w["issued_on"] for j in range(m - 3, m + 1))
        down = {
            k
            for k in donors
            if prod(2 * prices[j][k] + 1 for j in range(m - 3, m)) < 2000**3
        }
        for k, v in a.items():
            peers = donors - {k}
            if sign(v) != -1 or sign(median(a[j] for j in peers)) != -1:
                continue
            values = [prices[j][k] for j in range(m - 3, m + 1)]
            n = len(peers & down)
            rising = min(values[:3]) > 1000
            ok = adjusted(values, -1) > 0
            weak = n >= 18
            dip = values[-1] < 1000
            flags = ""
            if ok:
                if rising and dip:
                    flags = "PB" if weak else "B"
                if weak and dip and adjusted(values[:3], -1) > 0:
                    flags += "C"
                if rising and not dip and weak:
                    flags += "D"
            dest = control if k in donors else rows
            dest.setdefault(t, {})[k] = {
                "actions": flags,
                "streak": rising,
                "retained": ok,
                "dip": dip,
                "falling": n,
            }
    return labels, rows, control


def verify_audit(q, keys, rows, labels, calls, prices):
    exclude = {
        ix(t) + j
        for t in ("2022-06", "2022-07", "2022-12", "2026-04")
        for j in range(1, 7)
    }
    samples = []
    paths = {}
    support = Counter()
    for t, batch in rows.items():
        months = set(range(ix(t) + 1, ix(t) + 7))
        for k in keys.intersection(batch):
            ticks = [prices[j][k] for j in sorted(months)]
            y = labels[t, k]
            if t >= "2022":
                support.update(n=1, up=int(sign(y) > 0))
                if sign(y) > 0:
                    paths.setdefault(t, {})[k] = trace(ticks)
            f = calls[t, k]
            fresh = not months.intersection(exclude)
            parts = {"all"}
            if fresh:
                parts.add("outside")
                if k != "北京":
                    parts.add("clean")
            if t >= "2022":
                parts.add("late")
            samples.append(
                (
                    batch[k]["actions"],
                    parts,
                    sign(y),
                    sign(adjusted(ticks, -1)),
                    abs(y + 0.5 * f) - abs(y - f),
                )
            )
    assert paths == q["paths"] and support == q["support"]
    for part, arms in q["parts"].items():
        for arm, r in arms.items():
            seq = [
                (h, a, d) for acts, ps, h, a, d in samples if arm in acts and part in ps
            ]
            h = [row[0] for row in seq]
            assert (r["n"], r["saved"], r["lost"], r["net"]) == (
                len(h),
                h.count(1),
                h.count(-1),
                sum(h),
            )
            assert r["adverse"] == sum(v[1] for v in seq)
            assert r["delta"] == pytest.approx(sum(v[2] for v in seq), abs=1e-10)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires frozen local inputs")
def test_independent_firstdip():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    base = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, lag in (("initial", 2), ("revision", 1)):
        z = doc["publication_proxy"][s]
        g = base[s]
        calls = {
            (w["origin"], k): c["forecast_pct"]["A"]
            for w in g["windows"]
            for k, c in w["cities"].items()
        }
        labels, rows, control = derive(g, dates, prices, lag)
        assert rows == z["rows"] and control == z["control"]
        verify_stats(z, g, labels, rows)
        donors = set(g["groups"]["donors"]) - {"兰州"}
        for name, q in z["dip"].items():
            peers = name == "peers"
            keys = donors if peers else set(g["groups"][name]) - donors
            verify_audit(q, keys, control if peers else rows, labels, calls, prices)
