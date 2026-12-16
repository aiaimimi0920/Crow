"""Audit convex optimality and the dated replay from first principles."""

from collections import defaultdict
from math import exp, fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_ninescope_replay import LAST as PARENT
from tests.analysis.test_city_resale_ninescope_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bearpair-20261216-v1.json"
SHA = "64a9b82efa38ac5d79bbeabfcb52ae96ce7b0d7ac288f477f7b8a0c158963ddb"


def vector(a, values):
    after = [values[i] for i in range(1, 12) if values[i - 1] < 0]
    nums = [a, values[11], fsum(values[9:]) / 3]
    for seq in (values, after):
        nums += [sum(v for v in seq if v * h > 0) / (len(seq) or 1) for h in (1, -1)]
    return [1, *[x / (abs(x) + 2) for x in nums], int(not after)]


def train_month(rows, train):
    data = [rows[k] for k in sorted(train) if k in rows]
    if not data:
        return None
    x, y = zip(*data, strict=True)
    return np.array(x), np.array(y, dtype=bool)


def optimum(book, ref):
    active = [r for r in book if r]
    split = [(x, y) for x, y in active if 0 < sum(y) < len(y)]
    if not split or len(book) < 36:
        assert ref is None
        return
    assert ref["months"] == len(active) and ref["split"] == len(split)
    for arm, n in (("P", 9), ("B", 4), ("C", 9), ("D", 1)):
        b = np.array(ref["beta"][arm])
        assert len(b) == n and np.all(np.isfinite(b))
        grad = b.copy()
        grad[0] = 1 / (1 + exp(-b[0])) - 0.5
        for features, y in active:
            x = features[:, :n]
            logits = x @ b
            residual = 1 / (1 + np.exp(-logits)) - y
            grad[0] += residual.mean()
            if arm == "C":
                grad[1:] += x[:, 1:].T @ residual / len(x)
            elif arm in "PB" and y.any() and not y.all():
                # Differentiate via each city's marginal pair weight, not feature differences.
                margins = logits[y][:, None] - logits[~y][None, :]
                mass = 1 / (1 + np.exp(margins)) / margins.size
                grad[1:] += x[~y, 1:].T @ mass.sum(axis=0) - x[y, 1:].T @ mass.sum(
                    axis=1
                )
        assert np.max(np.abs(grad)) < 1e-9


def independent(g, stage, z, dates, prices):
    labels, moves, books = {}, defaultdict(dict), {}
    seq = g["windows"]
    pools = {"joint": "market16", "market16": "donors"}
    start = ix("2014-02")
    seen = set()
    for w in seq:
        t, at = w["origin"], w["issued_on"]
        i = ix(t)
        m = i - (2 if stage == "initial" else 1)
        assert (
            ix(w["reference_month"]) == m == max(j for j, v in dates.items() if v <= at)
        )
        assert at == (t if stage == "initial" else dates[m])
        rows = {}
        for k, c in w["cities"].items():
            y = (prod(prices[j][k] for j in range(i + 1, i + 7)) - 10**18) / 10**16
            labels[t, k] = y
            a = c["forecast_pct"]["A"]
            if i >= start and sign(a) < 0:
                assert all(dates[j] <= at for j in range(m - 11, m + 1))
                rows[k] = (
                    vector(a, [prices[j][k] - 1000 for j in range(m - 11, m + 1)]),
                    sign(y) > 0,
                )
        if i < start:
            continue
        books[i] = {
            name: train_month(rows, g["groups"][src]) for name, src in pools.items()
        }
        end = m - 7
        if end < start:
            continue
        model = z["models"][t]
        seen.add(t)
        assert ix(model["last"]) == end
        assert all(dates[j] < at for j in range(max(start, end - 35) + 1, end + 7))
        for name, src in pools.items():
            assert not set(g["groups"][name]) & set(g["groups"][src])
            fit = model["fits"].get(name)
            optimum([books[j][name] for j in range(max(start, end - 35), end + 1)], fit)
            if not fit:
                continue
            for k in g["groups"][name]:
                if k not in rows:
                    continue
                x = rows[k][0]
                scores = {}
                for a, b in fit["beta"].items():
                    s = fsum(x[j] * v for j, v in enumerate(b))
                    p = 1 / (1 + exp(-s))
                    saved = z["rows"][t][k]["scores"][a]
                    assert abs(p - saved) < 5.01e-13
                    scores[a] = saved
                flags = "".join(a for a in "PBCD" if scores[a] > 0.5)
                moves[t][k] = {"actions": flags, "scores": scores}
    assert z["models"].keys() == seen and z["rows"] == moves
    return labels, moves


def interval(differences, ref):
    n = len(differences)
    rng = np.random.default_rng(20261216)
    starts = rng.integers(n, size=(4000, (n + 11) // 12))
    repeated = np.tile(np.array(differences, dtype=float), 2)
    indices = np.hstack(
        [(starts[:, j, None] + np.arange(12)) for j in range(starts.shape[1])]
    )[:, :n]
    samples = repeated[indices]
    nonempty = samples[np.isfinite(samples).any(axis=1)]
    if not len(nonempty):
        assert ref is None
        return
    assert ref["valid"] == len(nonempty)
    assert ref["interval"] == pytest.approx(
        np.percentile(np.nanmean(nonempty, axis=1), [2.5, 97.5])
    )


def diagnostics(z, g, labels, moves):
    for group, record in z["signal"].items():
        seq = g["windows"][0 if group == "primary" else 19 :]
        for tag, r in record["rank"].items():
            keys = set(g["groups"][group])
            if tag == "outside":
                keys.discard("北京")
            for arm in "PBCDA":
                captures, errors, monthly, diffs = [], [], [], []
                rises = 0
                for w in seq:
                    t = w["origin"]
                    if tag == "late" and t[:4] < "2022":
                        continue
                    data = moves.get(t, {})
                    cities = sorted(keys.intersection(data))
                    y = {k: sign(labels[t, k]) > 0 for k in cities}
                    rises += sum(y.values())

                    def values(a, w=w, data=data, cities=cities):
                        return {
                            k: w["cities"][k]["forecast_pct"]["A"]
                            if a == "A"
                            else data[k]["scores"][a]
                            for k in cities
                        }

                    p = values(arm)
                    errors.extend((p[k] - y[k]) ** 2 for k in cities)
                    if p:
                        top = [y[k] for k, v in p.items() if v == max(p.values())]
                        captures.append(sum(top) / len(top))
                    if not any(y.values()) or all(y.values()):
                        diffs.append(None)
                        continue

                    def rank(v, cities=cities, y=y):
                        losses = sorted(v[k] for k in cities if not y[k])
                        points = [
                            1 if v[k] > s else 0 if v[k] < s else 0.5
                            for k in cities
                            if y[k]
                            for s in losses
                        ]
                        return sum(points) / len(points)

                    monthly.append(rank(p))
                    diffs.append(rank(values("P")) - monthly[-1])
                assert (len(captures), len(errors), len(monthly), rises) == (
                    r["months"],
                    r["n"],
                    r["split"],
                    r["up"],
                )
                assert abs(fsum(captures) - r["first"][arm]) < 1e-10
                if monthly:
                    assert abs(fsum(monthly) / len(monthly) - r["pairs"][arm]) < 1e-10
                if arm != "A" and errors:
                    assert abs(fsum(errors) / len(errors) - r["brier"][arm]) < 1e-10
                if arm in "ABC":
                    interval(diffs, r["lift"][arm])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_bearpair_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    for stage, g in read("city-resale-dissentrank-20261216-v1.json")[
        "publication_proxy"
    ].items():
        z = doc["publication_proxy"][stage]
        labels, moves = independent(g, stage, z, dates, prices)
        verify_stats(z, g, labels, moves)
        diagnostics(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
