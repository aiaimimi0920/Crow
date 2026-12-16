"""Second implementation: rank individual historic cases then compress by origin."""

from collections import defaultdict
from fractions import Fraction
from itertools import product
from math import fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathmix_replay import verify_interval
from tests.analysis.test_city_resale_pathquota_replay import cohorts
from tests.analysis.test_city_resale_pathshock_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathshock_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-pathpeer-20261216-v1.json"
SHA = "596c08186f5ba08fa7df5044b81703020ebca096ca36a12768ae1293dcfc10dd"


def forecast(x, bank):
    same = bank[bank[:, 0] * x[0] > 0]
    if len(set(same[:, 4])) < 6:
        return None
    diff = np.abs(same[:, :4] - x)
    probs = {}
    for arm, cols in zip("PBCD", ((0, 1, 2), (0, 1), (0, 2), (0, 1, 3)), strict=True):
        distances = diff[:, cols].sum(axis=1).round(10)
        ranking = np.argsort(distances)
        weights = defaultdict(list)
        months = {}
        for i in ranking:
            distance = distances[i]
            if len(months) >= 6 and distance > max(months.values()):
                break
            j = same[i, 4]
            if j not in months:
                months[j] = distance
            if distance == months[j]:
                weights[j].append(int(same[i, 5]))
        buckets = defaultdict(list)
        for t, dist in months.items():
            buckets[dist].append(Fraction(sum(weights[t]), len(weights[t])))
        seats = 6
        total = Fraction()
        for d in sorted(buckets):
            n = min(seats, len(buckets[d]))
            total += sum(buckets[d]) * n / len(buckets[d])
            seats -= n
        rate = total / 6
        probs[arm] = [rate.numerator, rate.denominator]
    return {
        "risk": probs,
        "actions": "".join(a for a, (n, d) in probs.items() if 2 * n > d),
    }


def verify_rank(windows, keys, data, truth, ref):
    months = {tag: [] for tag in ref}
    for w in windows[-156:]:
        t = w["origin"]
        now = data[t]
        active = set(keys) & now.keys()
        errors = [k for k in active if now[k][0] * truth[t, k] < 0]
        correct = [k for k in active if now[k][0] * truth[t, k] > 0]
        parts = {tag: [] for tag in ref}
        for i, j in product(errors, correct):
            a, b = now[i], now[j]
            if a[0] * b[0] < 0 or abs(a[0] - b[0]) > 1 / 6 + 1e-11:
                continue

            def values(x):
                return np.array([x[2], x[3], x[1], x[2] - x[3], x[0]]) * sign(x[0])

            wins = (1 + np.sign((values(b) - values(a)).round(10))) / 2
            parts["all"].append(wins)
            if a[1] == b[1]:
                parts["same"].append(wins)
                if a[2] != b[2]:
                    parts["distinct"].append(wins)
        for tag, v in parts.items():
            months[tag].append(v)
    for tag, q in ref.items():
        calendar = months[tag]
        assert q["pairs"] == sum(map(len, calendar))
        active = [np.mean(v, axis=0) for v in calendar if v]
        assert len(active) == q["months"]
        if not active:
            assert set(q["accuracy"].values()) == {None}
            assert all(
                x == {"empty": 4000, "bounds": None} for x in q["interval"].values()
            )
            continue
        for arm, v in zip(
            ("new", "expected", "resale", "shock", "small"),
            np.mean(active, axis=0),
            strict=True,
        ):
            assert abs(q["accuracy"][arm] - v) < 1e-12
        diff = [[np.mean([p[0] - p[-1] for p in v])] if v else [] for v in calendar]
        for width in (12, 24):
            verify_interval(diff, width, q["interval"][str(width)])


def verify_control(rows, keys, labels, data, ref):
    for a, stats in ref.items():
        changed = []
        gains = []
        for t, batch in rows.items():
            for k in set(keys) & batch.keys():
                r = batch[k]
                value = -sign(data[t][k][0]) * sign(labels[t, k])
                p = Fraction(*r["risk"]["P"])
                q = Fraction(*r["risk"][a])
                gains.append(float((q - p) * (q + p - 2 * int(value == 1))))
                changed.append((int(2 * p > 1) - int(2 * q > 1), value))
        assert stats["n"] == len(gains)
        assert abs(fsum(gains) / len(gains) - stats["gain"]) < 1e-12
        for name, d in (("add", 1), ("remove", -1)):
            subset = [v for j, v in changed if j == d]
            assert stats[name] == len(subset)
            assert stats[name + "_net"] == d * sum(subset)


def verify(g, z, prior, dates, prices, lag):
    seq = g["windows"]
    data = {}
    labels = {}
    bridge = {}
    for i, w in enumerate(seq):
        t = w["origin"]
        m = ix(t) - lag
        assert (
            m
            == ix(w["reference_month"])
            == max(j for j, dt in dates.items() if dt <= w["issued_on"])
        )
        data[t] = {}
        for k in w["cities"]:
            labels[t, k] = (
                prod(prices[ix(t) + j][k] for j in range(1, 7)) - 10**18
            ) / 10**16
            bridge[t, k] = prices[m + 1][k] - 1000
        for k, r in prior.get(t, {}).items():
            x = r["now"]
            data[t][k] = [
                r["a"] * 10 / 6,
                prices[m][k] - 1000,
                x["raw"],
                x["raw"] - x["e"],
            ]
        valid = [
            v["origin"]
            for v in seq[:i]
            if ix(v["origin"]) + 6 < m
            and max(dates[ix(v["origin"]) + q] for q in range(1, 7)) < w["issued_on"]
        ]
        assert len(valid) == z["end"][i]
        chosen = valid[-36:]
        expected = {}
        if len(chosen) == 36 and all(data[j] for j in chosen):
            for _, ids, pool in cohorts(g["groups"]):
                bank = np.array(
                    [
                        [*data[j][k], ix(j), int(data[j][k][0] * labels[j, k] < 0)]
                        for j in chosen
                        for k in pool
                        if k in data[j]
                    ]
                )
                for k in set(ids) & data[t].keys():
                    if v := forecast(data[t][k], bank):
                        expected[k] = v
        assert expected == z["rows"].get(t, {})
    verify_stats(z, g, labels, z["rows"])
    for name, q in z["signal"].items():
        keys = g["groups"][name]
        verify_rank(seq, keys, data, labels, q["target"])
        verify_rank(seq, keys, data, bridge, q["next"])
        verify_control(z["rows"], keys, labels, data, q["controls"])
        assert q["no_beijing"] == sum(
            -sign(data[t][k][0]) * sign(labels[t, k])
            for t, batch in z["rows"].items()
            for k, r in batch.items()
            if k in keys and k != "北京" and "P" in r["actions"]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_peer_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    prior = read(PARENT)["publication_proxy"]
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    for s, g in panel.items():
        verify(
            g,
            doc["publication_proxy"][s],
            prior[s]["rows"],
            dates,
            prices,
            2 if s == "initial" else 1,
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
