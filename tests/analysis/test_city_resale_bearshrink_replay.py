"""Audit the calibration support, leave-period-out weights and block comparisons."""

from collections import defaultdict
from fractions import Fraction
from math import fsum, prod

import numpy as np
import pytest

from tests.analysis.test_city_resale_bearbase_replay import LAST as PARENT
from tests.analysis.test_city_resale_bearbase_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_bearbase_replay import check_summary
from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathswap_replay import verify_stats

LAST = "city-resale-bearshrink-20261216-v1.json"
SHA = "9b8edc8231ce904f5e0692d1c0acdcdf56dd53c6b7f82ab15643de5580b11737"


def partition(g):
    plans = {"protected": (g["primary"] + g["external"], g["donors"])}
    for label, group, n in (("donor", "donors", 3), ("other", "market16", 2)):
        members = sorted(g[group])
        for j in range(n):
            held = [k for i, k in enumerate(members) if i % n == j]
            plans[label + str(j)] = (held, set(members) - set(held))
    assert sum(len(v[0]) for v in plans.values()) == 68
    return plans


def minimum(points):
    # Independent least squares on the raw probabilities after omitting a block.
    if len(points) < 12:
        return None
    p = np.asarray([u for month in points for u, _ in month])
    y = np.asarray([v for month in points for _, v in month])
    return min(1.0, float(p @ y / (p @ p))) if p.any() else 0.0


def check_fit(series, ref):
    points = [v for v in series if v]
    if len(points) < 12:
        assert ref is None
        return None
    n = sum(map(len, points))
    yes = sum(y for month in points for _, y in month)
    assert (len(points), n, yes) == (ref["months"], ref["n"], ref["up"])
    w = minimum(points)
    assert abs(ref["w"] - w) < 1e-12
    a = b = Fraction(0)
    for month in points:
        for p, y in month:
            x = Fraction(str(p))
            a += x * int(y) / len(month)
            b += x * x / len(month)
    equal = min(a / b, 1) if b else 0
    assert abs(ref["equal"] - float(equal)) < 1e-12
    trial = [
        minimum([v for i, v in enumerate(series) if v and not j <= i < j + 6])
        for j in range(31)
    ]
    valid = [u for u in trial if u is not None]
    assert ref["unsupported"] == 31 - len(valid)
    assert ref["range"] == pytest.approx([min(valid), max(valid)] if valid else [])
    return w, yes / n, float(equal), min(valid) if len(valid) == 31 else 0.0


def rebuild(g, z, prior, stage, dates, prices):
    moves = defaultdict(dict)
    labels, history = {}, {}
    plans = partition(g["groups"])
    seen = set()
    for w in g["windows"]:
        t, issued = w["origin"], w["issued_on"]
        m = ix(t) - (2 if stage == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, v in dates.items() if v <= issued)
        )
        assert issued == (t if stage == "initial" else dates[m])
        predictions = prior["rows"].get(t, {})
        rows = history[ix(t)] = {}
        for k in w["cities"]:
            y = (
                prod(prices[j][k] for j in range(ix(t) + 1, ix(t) + 7)) - 10**18
            ) / 10**16
            labels[t, k] = y
            if k in predictions:
                rows[k] = (predictions[k]["scores"]["P"], sign(y) > 0)
        end = m - 7
        ref = z["models"].get(t, {}).get("fits", {})
        if ref:
            seen.add(t)
            assert ix(z["models"][t]["last"]) == end
        if end - 35 < min(history):
            assert not ref
            continue
        assert max(dates[j] for j in range(end - 34, end + 7)) < issued
        for name, (held, pool) in plans.items():
            assert not set(held) & set(pool)
            series = [
                [history[j][k] for k in sorted(pool) if k in history[j]]
                for j in range(end - 35, end + 1)
            ]
            est = check_fit(series, ref.get(name))
            if not est:
                continue
            weight, constant, equal, low = est
            for k in held:
                if k not in rows:
                    continue
                p = rows[k][0]
                saved = z["rows"][t][k]["scores"]
                for a, x in zip(
                    "PBCD", (p * weight, p, constant, p * equal), strict=True
                ):
                    assert abs(saved[a] - x) < 5.02e-13
                actions = "".join(a for a in "PBCD" if saved[a] > 0.5)
                moves[t][k] = {
                    "actions": actions,
                    "scores": saved,
                    "stable": "P" in actions and round(low * p, 12) > 0.5,
                    "fold": name,
                }
    assert z["models"].keys() == seen and moves == z["rows"]
    return labels, moves


def check_scores(g, z, labels, moves):
    for group, r in z["signal"].items():
        seq = g["windows"][0 if group == "primary" else 19 :]
        for tag, stats in r["study"].items():
            times = [w["origin"] for w in seq]
            if tag == "recent":
                times = times[-70:]
            if tag == "late":
                times = [t for t in times if ix(t) >= ix("2022-01")]
            data = []
            counts = []
            gains = defaultdict(list)
            for t in times:
                used = [
                    (moves[t][k], sign(labels[t, k]))
                    for k in g["groups"][group]
                    if k in moves.get(t, {}) and (tag != "outside" or k != "北京")
                ]
                counts.append(len(used))
                data.extend(used)
                for a in "BCDZ":
                    diff = []
                    for v, y in used:
                        p = v["scores"]["P"]
                        q = v["scores"].get(a, 0)
                        diff.append((q - p) * (q + p - 2 * (y > 0)))
                    gains[a].append(fsum(diff))
            check_summary(data, stats)
            keep = [y for v, y in data if v["stable"]]
            assert stats["stable"] == {"n": len(keep), "net": sum(keep)}
            assert stats["Z"]["brier"] == pytest.approx(stats["up"] / len(data))
            n = len(times)
            seeds = np.random.default_rng(20261216).integers(
                n, size=(4000, (n + 11) // 12)
            )
            picks = np.hstack(
                [seeds[:, j, None] + np.arange(12) for j in range(seeds.shape[1])]
            )[:, :n]
            total = np.array(counts * 2)[picks].sum(axis=1)
            ok = total > 0
            for a, x in gains.items():
                ref = stats["gain"][a]
                value = np.array(x * 2)[picks].sum(axis=1)
                assert ref["valid"] == ok.sum()
                assert np.percentile(
                    value[ok] / total[ok], [2.5, 97.5]
                ) == pytest.approx(ref["interval"])


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_bearshrink_replay():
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
        labels, moves = rebuild(g, z, prior[stage], stage, dates, prices)
        verify_stats(z, g, labels, moves)
        check_scores(g, z, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
