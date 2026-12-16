"""Recreate the 36-month match as a matrix and verify outcomes on all windows."""

from collections import Counter, defaultdict
from decimal import Decimal
from math import prod
from statistics import fmean

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_rollprior_replay import LAST as PARENT
from tests.analysis.test_city_resale_rollprior_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-synthgap-20261216-v1.json"
SHA = "4362fb07e6cac256891c949153e51277512024bcd409b32183d3817519a309a7"


def levels(k, weights, values, d):
    n = sum(weights.values())

    def avg(i):
        return sum(w * values[j][i] for j, w in weights.items())

    m = avg(0)
    x = values[k][1] * n - avg(1)
    stress = values[k][2 + (d < 0)] * n - avg(2 + (d > 0))
    return [float(v / n) for v in (m, x, m + x, m + stress)]


def match(w, s, prices, dates, fs, truth, pools):
    t = w["origin"]
    m = ix(t) - (2 if s == "initial" else 1)
    assert m == ix(w["reference_month"]) and dates[m] <= w["issued_on"] < dates[m + 1]
    span = range(m - 38, m + 1)
    if span.start < min(prices):
        return {}
    assert all(dates[j] <= w["issued_on"] for j in span)
    keys = sorted(set.intersection(set(w["cities"]), *(set(prices[j]) for j in span)))
    if not keys:
        return {}
    raw = np.array([[prices[j][k] for j in span] for k in keys], dtype=np.int64)
    hist = raw[:, :36]
    sq = hist @ hist.T
    dist = sq.diagonal()[:, None] + sq.diagonal()[None, :] - 2 * sq
    values = {}
    for i, k in enumerate(keys):

        def gain(shift, i=i):
            return (
                prod((Decimal(int(v)) + Decimal(shift) / 2) / 1000 for v in raw[i, -3:])
                * 100
                - 100
            )

        values[k] = [
            round(Decimal(str(fs[s, t, k]["R"])), 12),
            gain(0),
            gain(1),
            gain(-1),
        ]
    out = {}
    for i, k in enumerate(keys):
        d = sign(fs[s, t, k]["R"])
        folds = {name: members for name, members in pools.items() if k not in members}
        if not d or not all(
            set(members) <= values.keys() for members in folds.values()
        ):
            continue
        z = {}
        flags = set("PBCD")
        for name, members in folds.items():
            ids = [keys.index(j) for j in members]
            costs = dist[i, ids].tolist()
            threshold = sorted(costs)[5]
            num = 6 - sum(v < threshold for v in costs)
            den = costs.count(threshold)
            weights = {
                j: den if v < threshold else num
                for j, v in zip(members, costs, strict=True)
                if v <= threshold
            }
            near = levels(k, weights, values, d)
            full = levels(k, dict.fromkeys(members, 1), values, d)
            actual = [
                sum(truth[t, j] * a for j, a in weights.items())
                / sum(weights.values()),
                fmean(truth[t, j] for j in members),
            ]
            z[name] = (threshold, weights, near, full, actual)
            for a, v in zip("PBCD", [near[3], full[3], near[2], near[0]], strict=True):
                if d * v >= 0:
                    flags.discard(a)
        out[t, k] = z, flags
    return out


def verify(r, expect, truth, prices, fs, s):
    t, k = r["origin"], r["city"]
    z, flags = expect
    assert set(r["actions"]) == flags and r["folds"].keys() == z.keys()
    for a, (cut, weights, near, full, actual) in z.items():
        got = r["folds"][a]
        assert (cut, weights) == (got["cut"], got["weights"])
        assert got["near"] == near and got["full"] == full
        assert got["outcomes"] == pytest.approx(actual, abs=1e-10)
    f = fs[s, t, k]["R"]
    d = sign(f)
    y = truth[t, k]
    assert r["R"] == f and r["h"] == d and r["y"] == pytest.approx(y, abs=1e-10)
    assert r["net"] == -d * sign(y)
    assert r["adverse"] == -d * sign(
        prod(2 * prices[j][k] + d for j in range(ix(t) + 1, ix(t) + 7)) - 2000**6
    )
    assert r["half"] == pytest.approx(abs(y - f / 2) - abs(y - f), abs=1e-10)


def metrics(v, rows):
    assert len(rows) == v["eligible"]
    for j, key in enumerate(("near", "full")):
        scores = []
        for r in rows:
            y = r["y"]
            a = np.array([z[key] for z in r["folds"].values()])
            u = np.array([z["outcomes"][j] for z in r["folds"].values()])
            m, x, level = a.T[:3]
            total = fmean(level)
            scores.append(
                [
                    np.mean(np.abs(q))
                    for q in (
                        x,
                        y - u - x,
                        y - u,
                        y - u - (r["R"] - m),
                        level - y,
                        m - y,
                        r["R"] - y,
                        total - y,
                    )
                ]
                + [int(sign(y) == sign(total))]
            )
        names = (
            "track",
            "gap",
            "flat",
            "local",
            "value",
            "market",
            "R",
            "ensemble",
            "hit_rate",
        )
        assert [v["errors"][key][i] for i in names] == pytest.approx(
            np.mean(scores, axis=0), abs=1e-10
        )
    for arm in "PBCD":
        pairs = Counter()
        selected = [r for r in rows if arm in r["actions"]]
        for r in selected:
            z = list(r["folds"].values())
            gap = fmean(q["full" if arm == "B" else "near"][1] for q in z)
            actual = r["y"] - fmean(q["outcomes"][int(arm == "B")] for q in z)
            pairs[f"{int(sign(gap) == sign(actual))},{int(r['net'] > 0)}"] += 1
        assert v["attribution"][arm]["pairs"] == pairs
        assert v["attribution"][arm]["half"] == pytest.approx(
            sum(r["half"] for r in selected)
        )
        q = v["audit"][arm]
        assert q["n"] == len(selected) and q["net"] == sum(r["net"] for r in selected)
        assert q["adverse"] == sum(r["adverse"] for r in selected)
        assert q["drop_six"] == min(
            [q["net"]]
            + [
                sum(
                    r["net"]
                    for r in selected
                    if not start <= ix(r["origin"]) < start + 6
                )
                for start in range(ix("2011-05"), ix("2026-05"))
            ]
        )


def outside(t):
    return (
        min(abs(ix(t) - ix(u)) for u in ("2022-06", "2022-07", "2022-12", "2026-04"))
        >= 6
    )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_synthgap():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        pool = sorted(g["groups"]["other48"])
        folds = {str(j): pool[j::3] for j in range(3)}
        seq = [w["origin"] for w in g["windows"]]
        expected = {}
        for w in g["windows"][19:]:
            expected.update(match(w, s, prices, dates, fs, truth, folds))
        for group in GROUPS:
            keys = g["groups"][group]
            q = results[s][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            assert len(rows) == len(q["ledger"])
            for (t, k), r in rows.items():
                assert k in keys and r["stage"] == s
                assert r["issued"] == g["windows"][seq.index(t)]["issued_on"]
                assert ix(r["month"]) == ix(t) - (2 if s == "initial" else 1)
                verify(r, expected.pop((t, k)), truth, prices, fs, s)
            pairs[group].extend(rows.values())
            whole = seq if group == "primary" else seq[19:]
            check_scores(
                q["outside"], keys, [t for t in whole if outside(t)], fs, s, truth, rows
            )
            for tag, batch in (
                ("all", whole),
                ("recent", seq[-70:]),
                ("late", seq[-52:]),
            ):
                check_scores(q[tag], keys, batch, fs, s, truth, rows)
                metrics(q[tag], [r for (t, k), r in rows.items() if t >= batch[0]])
        assert not expected
    for group, z in pairs.items():
        for g in results.values():
            assert g[group]["paired"] == combine(z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
