"""Audit exposure calibration from monthly labels and each frozen ordering."""

from collections import defaultdict
from math import exp, fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearpair_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearpair_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearpair_replay import vector
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bearbase-20261216-v1.json"
SHA = "7582070829971449036d0d97b0d87bdbd2a67d8dccd4f61b093b80bf88b0bd27"


def probability(x):
    return 1 / (1 + exp(-x))


def inspect_model(params, donor, dates, at, history, last, slopes):
    grad = {a: [probability(b) - 0.5, s] for a, (b, s) in params.items()}
    for j in range(last - 35, last + 1):
        assert max(dates[u] for u in range(j + 1, j + 7)) < at
        rows = [history[j][k] for k in donor if k in history[j]]
        if not rows:
            continue
        scores = [
            (fsum(v * w for v, w in zip(x, slopes, strict=True)), y) for x, y in rows
        ]
        for a, (b, s) in params.items():
            n = len(donor) if a in "PB" else len(rows)
            x = 2 * len(rows) / len(donor) - 1 if a in "PC" else 0
            d = fsum(probability(raw + b + s * x) - y for raw, y in scores) / n
            grad[a][0] += d
            grad[a][1] += x * d
    assert max(abs(v) for row in grad.values() for v in row) < 1e-9


def verify(g, stage, z, prior, dates, prices):
    moves = defaultdict(dict)
    labels, history = {}, {}
    assert z["models"].keys() == {t for t, q in prior["models"].items() if q["fits"]}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - (2 if stage == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, v in dates.items() if v <= w["issued_on"])
        )
        assert w["issued_on"] == (t if stage == "initial" else dates[m])
        month = history[ix(t)] = {}
        for k, c in w["cities"].items():
            y = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            labels[t, k] = y
            a = c["forecast_pct"]["A"]
            if ix(t) >= ix("2014-02") and sign(a) < 0:
                x = vector(a, [prices[j][k] - 1000 for j in range(m - 11, m + 1)])[1:]
                month[k] = (x, sign(y) > 0)
        if t not in z["models"]:
            continue
        ref = prior["models"][t]
        assert ix(ref["last"]) == m - 7
        assert z["models"][t].keys() == ref["fits"].keys()
        for name, params in z["models"][t].items():
            pool = g["groups"]["donors" if name == "market16" else "market16"]
            recipients = g["groups"][name]
            assert not set(pool) & set(recipients)
            slopes = ref["fits"][name]["beta"]["P"][1:]
            inspect_model(params, pool, dates, w["issued_on"], history, m - 7, slopes)
            keys = sorted(set(month) & set(recipients))
            h = len(keys) / len(recipients)
            for k in keys:
                v = fsum(a * b for a, b in zip(month[k][0], slopes, strict=True))
                scores = z["rows"][t][k]["scores"]
                for arm, (b, s) in params.items():
                    assert (
                        abs(scores[arm] - probability(b + s * (2 * h - 1) + v))
                        < 5.01e-13
                    )
                assert scores["D"] == prior["rows"][t][k]["scores"]["P"]
                actions = "".join(a for a in "PBCD" if scores[a] > 0.5)
                moves[t][k] = {"scores": scores, "h": h, "actions": actions}
    assert moves == z["rows"] and moves.keys() == prior["rows"].keys()
    return labels, moves


def check_summary(data, r):
    assert (len(data), sum(y == 1 for _, y in data)) == (r["n"], r["up"])
    for a in "PBCD":
        p = [v["scores"][a] for v, _ in data]
        results = [y for v, y in data if v["scores"][a] > 0.5]
        q = r[a]
        assert (len(results), results.count(1), results.count(-1)) == (
            q["n"],
            q["saved"],
            q["wrong"],
        )
        assert abs(sum(p) - q["expected"]) < 1e-9
        if data:
            assert (
                abs(
                    sum((v["scores"][a] - (y == 1)) ** 2 for v, y in data) / len(data)
                    - q["brier"]
                )
                < 1e-10
            )
        else:
            assert q["brier"] is None


def audit(z, g, labels, moves):
    for name, q in z["signal"].items():
        summary = q["calibration"]
        sets = defaultdict(list)
        counts, improvements = [], []
        seq = g["windows"][0 if name == "primary" else 19 :]
        for i, w in enumerate(seq):
            t = w["origin"]
            n = 0
            gain = 0.0
            for k in g["groups"][name]:
                if k not in moves.get(t, {}):
                    continue
                r = moves[t][k]
                row = (r, sign(labels[t, k]))
                n += 1
                d, p = r["scores"]["D"], r["scores"]["P"]
                gain += (d - p) * (d + p - 2 * (row[1] == 1))
                sets["all"].append(row)
                sets["majority" if r["h"] > 0.5 else "minority"].append(row)
                if i >= len(seq) - 70:
                    sets["recent"].append(row)
                if ix(t) >= ix("2022-01"):
                    sets["late"].append(row)
                if k != "北京":
                    sets["outside"].append(row)
            counts.append(n)
            improvements.append(gain)
        for tag in summary.keys() - {"gain"}:
            check_summary(sets[tag], summary[tag])
        m = len(seq)
        rng = np.random.default_rng(20261216)
        starts = rng.integers(m, size=(4000, (m + 11) // 12))
        picks = np.hstack(
            [starts[:, j, None] + np.arange(12) for j in range(starts.shape[1])]
        )[:, :m]
        n = np.array(counts * 2)[picks].sum(axis=1)
        gain = np.array(improvements * 2)[picks].sum(axis=1)
        assert int((n > 0).sum()) == summary["gain"]["valid"]
        assert np.percentile(gain[n > 0] / n[n > 0], [2.5, 97.5]) == pytest.approx(
            summary["gain"]["interval"]
        )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_bearbase_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    prior = read(PARENT)["publication_proxy"]
    for stage, g in read("city-resale-dissentrank-20261216-v1.json")[
        "publication_proxy"
    ].items():
        z = doc["publication_proxy"][stage]
        labels, moves = verify(g, stage, z, prior[stage], dates, prices)
        verify_stats(z, g, labels, moves)
        audit(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
