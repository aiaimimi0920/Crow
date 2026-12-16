"""Independent augmented least squares, matched-pair and full outcome replay."""

from collections import defaultdict
from math import fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathmix_replay import verify_interval
from tests.analysis.test_city_resale_pathsize_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathsize_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathshock-20261216-v1.json"
SHA = "5059f7e8649ece73dd262e7731609dd190dbacf7bdb758e77e0e201c31a1904c"


def inputs(read):
    dates, prices = tables(read)
    new = defaultdict(dict)
    for name in ("dual-source-20261213", "reference-20261214"):
        for row in read("city-newhome-" + name + "-v1.json")["sources"]:
            m = ix(row["observation_month"])
            assert dates[m] == row["public_by_day"]
            for k, v in row["ticks"].items():
                assert k not in new[m]
                new[m][k] = v[0] - 1000
    return dates, prices, new


def verify_fit(m, k, prices, new, row):
    x = [[1, prices[j][k] - 1000, new[j - 1][k]] for j in range(m - 24, m + 1)]
    y = [new[j][k] for j in range(m - 24, m + 1)]
    beta = np.linalg.lstsq(
        x[:-1] + [[0, 1, 0], [0, 0, 1]], y[:-1] + [0, 0], rcond=None
    )[0]
    residual = y - np.array(x) @ beta
    assert row["raw"] == y[-1]
    assert abs(residual[-1] - row["e"]) < 5.2e-11
    assert abs(np.linalg.norm(residual[:-1]) / np.sqrt(24) - row["s"]) < 5.2e-11


def verify_calls(seq, rows, dates, prices, new, lag):
    labels, bridge = {}, {}
    for w in seq:
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        assert w["issued_on"] == (t if lag == 2 else dates[m])
        for k, cell in w["cities"].items():
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
            bridge[t, k] = prices[m + 1][k] - 1000
            a = cell["forecast_pct"]["A"]
            if m < min(new) + 26 or not sign(a):
                assert k not in rows.get(t, {})
                continue
            r = rows[t][k]
            assert a == r["a"]
            x, y = r["now"], r["prior"]
            verify_fit(m, k, prices, new, x)
            verify_fit(m - 1, k, prices, new, y)
            h = sign(a)
            cut = round(abs(a) / 0.6, 10)
            flags = {}
            for arm, q in (("P", x), ("B", x), ("C", y), ("D", x)):
                value = q["raw" if arm == "B" else "e"]
                want = h if arm == "D" else -h
                flags[arm] = (
                    q["raw"] * want > 0 and value * want > q["s"] and value * want > cut
                )
            assert r["actions"] == "".join(k for k in flags if flags[k])
    return labels, bridge


def verify_pairs(seq, keys, rows, labels, ref):
    calendar = []
    pairs = 0
    for w in seq[-156:]:
        t = w["origin"]
        batch = rows.get(t, {})
        wrong, right = [], []
        for k in set(keys) & batch.keys():
            r = batch[k]
            a = r["a"]
            h = sign(a)
            risk = [
                -h * r["now"]["e"],
                -h * r["now"]["raw"],
                -h * r["prior"]["e"],
                -abs(a),
            ]
            if sign(labels[t, k]):
                (wrong if h * labels[t, k] < 0 else right).append((a, risk))
        sample = []
        for a, x in wrong:
            for b, y in right:
                if a * b > 0 and abs(a - b) <= 0.10000000001:
                    sample.append(
                        [0.5 * ((u >= v) + (u > v)) for u, v in zip(x, y, strict=True)]
                    )
        pairs += len(sample)
        calendar.append(np.mean(sample, axis=0) if sample else None)
    active = [v for v in calendar if v is not None]
    assert (pairs, len(active)) == (ref["pairs"], ref["months"])
    for k, v in zip(("P", "B", "C", "small"), np.mean(active, axis=0), strict=True):
        assert abs(v - ref["accuracy"][k]) < 1e-12
    diffs = [[] if v is None else [v[0] - v[3]] for v in calendar]
    for width in (12, 24):
        verify_interval(diffs, width, ref["interval"][str(width)])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_shock_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices, new = inputs(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        z = doc["publication_proxy"][s]
        seq = g["windows"]
        rows = z["rows"]
        labels, bridge = verify_calls(
            seq, rows, dates, prices, new, 2 if s == "initial" else 1
        )
        verify_stats(z, g, labels, rows)
        for group, ref in z["signal"].items():
            keys = g["groups"][group]
            verify_pairs(seq, keys, rows, labels, ref["target"])
            verify_pairs(seq, keys, rows, bridge, ref["next"])
            batch = [
                (t, k, r) for t, b in rows.items() for k, r in b.items() if k in keys
            ]
            assert ref["scored"] == len(batch)
            for a, v in ref["actions"].items():
                act = [(t, k, sign(r["a"])) for t, k, r in batch if a in r["actions"]]
                assert v == {
                    "n": len(act),
                    "next_opposite": sum(h * bridge[t, k] < 0 for t, k, h in act),
                    "saved": sum(h * sign(labels[t, k]) < 0 for t, k, h in act),
                    "wrong": sum(h * sign(labels[t, k]) > 0 for t, k, h in act),
                }
                if a == "P":
                    assert ref["no_beijing"] == fsum(
                        -h * sign(labels[t, k]) for t, k, h in act if k != "北京"
                    )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
