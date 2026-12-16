"""Rebuild ranks by sorting, fit weighted augmented matrices on direct calendar slices."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from fractions import Fraction
from math import fsum, prod, sqrt
from statistics import mean

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathrisk_replay import (
    GROUPS,
    history,
    verify_alert,
)

LAST = "city-resale-pathrank-20261216-v1.json"
SHA = "2a187047135e0e7e5d5ec2eb246844c97059b2d4f39ff85b3574d54ddc611025"
ORDER = ["recent", "D", "B", "C", "P"]


def cross_sections(g, states, prices):
    features = []
    labels = []
    for w, codes in zip(g["windows"], states, strict=True):
        t, m = ix(w["origin"]), ix(w["reference_month"])
        labels.append(
            {
                k: (prod(prices[t + h][k] for h in range(1, 7)) - 10**18) / 10**16
                for k in w["cities"]
            }
        )
        data = {}
        groups = defaultdict(dict)
        for k, code in codes.items():
            a, b, c = [prices[q][k] for q in range(m - 2, m + 1)]
            h = code[0]
            groups[k in g["groups"]["joint"], h][k] = (
                -abs(w["cities"][k]["forecast_pct"]["A"]),
                -h * a * b * c,
                -h * Fraction(c**2, b * a),
            )
        for (_, h), block in groups.items():
            order = [sorted(v) for v in zip(*block.values(), strict=True)]
            for k, vs in block.items():
                ranks = [
                    (bisect_left(x, v) + bisect_right(x, v)) / len(x) / 2 - 0.5
                    for x, v in zip(order, vs, strict=True)
                ]
                data[k] = (h, sign(-h * vs[1] - 10**9), np.array(ranks))
        features.append(data)
    return features, labels


def sample(rows, y, pool):
    ids = [k for k in pool if k in rows]
    n = len(ids)
    market = []
    within = []
    centers = {}
    for h in (-1, 1):
        sub = [k for k in ids if rows[k][0] == h]
        x = np.array([1, len(sub) / n, sum(rows[k][1] == h for k in ids) / n])
        center = np.mean([rows[k][2] for k in sub], axis=0) if sub else None
        centers[h] = x, center
        for k in sub:
            hit = int(h * sign(y[k]) < 0)
            market.append([*x, hit])
            # A zero-sum design absorbs each direction's mean without centering y.
            within.append([*(rows[k][2] - center), hit])
    return np.array(market) / sqrt(n), np.array(within) / sqrt(n), centers


def fit(rows):
    market, within = [np.vstack(x) for x in zip(*(v[:2] for v in rows), strict=True)]
    base = market[:, 0] @ market[:, 3] / 36
    result = [base]
    for data, indices in (
        (market, [0, 1, 2]),
        (within, [0]),
        (within, [1, 2]),
        (within, [0, 1, 2]),
    ):
        penalty = np.eye(len(indices))
        if data is market:
            penalty[0, 0] = 0
        design = np.vstack([data[:, indices], penalty])
        target = np.concatenate([data[:, 3], np.zeros(len(indices))])
        beta = np.linalg.lstsq(design, target, rcond=None)[0]
        full = np.zeros(3)
        full[indices] = beta
        result.append(full)
    return result


def verify_scores(blocks, doc):
    by_year = defaultdict(list)
    expected = 0
    for (t, _), batch in blocks.items():
        expected += sum(v[4] > 0.5 for v in batch) * mean(v[-2] for v in batch)
        for v in batch:
            by_year[t // 12].append((v[2] - v[-1]) ** 2 - (v[4] - v[-1]) ** 2)
    assert abs(expected - doc["expected_net"]) < 1e-10
    assert (
        abs(
            min(
                mean(x for y, b in by_year.items() if z != y for x in b)
                for z in by_year
            )
            - doc["drop_year"]
        )
        < 1e-11
    )
    for i, name in enumerate(ORDER):
        z = doc["scores"][name]
        verify_alert(blocks, z, i)
        losses = []
        auc = []
        for b in blocks.values():
            e = [v[i] - v[-1] for v in b]
            mu = mean(e)
            losses.extend((x - mu) ** 2 for x in e)
            wins = [
                (p[i] > q[i]) + 0.5 * (p[i] == q[i])
                for p in b
                if p[-1]
                for q in b
                if not q[-1]
            ]
            if wins:
                auc.append(mean(wins))
        assert (
            len(auc) == z["pair_blocks"] and abs(mean(auc) - z["balanced_auc"]) < 1e-11
        )
        assert abs(mean(losses) - z["within"]) < 1e-11
        assert abs(z["between"] + z["within"] - z["brier"]) < 1e-11


def verify(stage, panel, z, series):
    dates, prices = series
    states, _ = history(panel, stage, dates, prices)
    g = panel[stage]
    features, labels = cross_sections(g, states, prices)
    groups = g["groups"]
    alerts = defaultdict(lambda: defaultdict(list))
    stats = defaultdict(list)
    for k in groups["joint"] + groups["market16"]:
        pool = [
            q
            for q in groups["market16" if k in groups["market16"] else "donors"]
            if q != k
        ]
        assert not set(pool).intersection(groups["primary"] + groups["external"])
        train = [
            sample(f, y, pool) if f else None
            for f, y in zip(features, labels, strict=True)
        ]
        for i, w in enumerate(g["windows"]):
            if k not in w["cities"]:
                continue
            t = ix(w["origin"])
            y = labels[i][k]
            f = w["cities"][k]["forecast_pct"]["A"]
            last = i - 8 - int(stage == "initial")
            anchor = z["forecasts"][i]
            assert anchor["origin"] == w["origin"] and anchor["last"] == (
                last if last >= 20 else None
            )
            entry = anchor["rows"].get(k)
            actions = ""
            if last >= 55 and k in features[i]:
                assert dates[ix(g["windows"][last]["origin"]) + 6] < w["issued_on"]
                h, _, rank = features[i][k]
                x, center = train[i][2][h]
                recent, beta, *local = fit(train[last - 35 : last + 1])
                d = x @ beta
                p = [
                    recent,
                    d,
                    *[d if center is None else d + (rank - center) @ r for r in local],
                ]
                assert (
                    max(
                        abs(a - b)
                        for a, b in zip(np.clip(p, 0, 1), entry[1:], strict=True)
                    )
                    < 1e-11
                )
                actions = "".join(
                    a for a in "PBCD" if round(float(p[ORDER.index(a)]), 12) > 0.5
                )
                assert actions == entry[0]
            else:
                assert entry is None
            outside = not any(
                q // 12 in (2014, 2018, 2021) or ix("2023-05") <= q <= ix("2023-08")
                for q in range(t - 5, t + 6)
            )
            for group in (*GROUPS, "external"):
                if k not in groups[group] or (group != "primary" and i < 19):
                    continue
                if entry:
                    for slot in (
                        ["comparison", "recent_comparison"]
                        if i >= 105
                        else ["comparison"]
                    ):
                        net = -sign(f) * sign(y)
                        alerts[group, slot][t, sign(f)].append(
                            (*entry[1:], net, net == 1)
                        )
                for tag, use in (
                    ("all", True),
                    ("recent", i >= 105),
                    ("outside", outside),
                ):
                    if use:
                        for arm in "PBCD":
                            v = -f / 2 if arm in actions else f
                            stats[group, tag, arm].append(
                                (sign(v) == sign(y), bool(sign(v)), abs(v - y))
                            )
    for (group, slot), blocks in alerts.items():
        verify_scores(blocks, z["audit"][group][slot])
    for (group, tag, arm), rows in stats.items():
        section = z["audit" if tag == "outside" else "results"][group][tag]
        x = section["scores"][arm]
        h, n, e = zip(*rows, strict=True)
        assert (len(rows), sum(h), sum(n)) == (
            section["n"],
            x["hits"],
            x["directional_n"],
        )
        assert abs(fsum(e) / len(rows) - x["mae_pp"]) < 1e-10


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_market_and_within_models():
    doc = load(LAST, SHA)

    def read(name):
        return load(name, doc["inputs"][name])

    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    series = tables(read)
    assert doc["score_order"] == ORDER
    for stage, z in doc["publication_proxy"].items():
        verify(stage, panel, z, series)
    assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
