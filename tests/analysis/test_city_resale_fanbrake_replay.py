"""Independent reconstruction of signals, changed calls, coverage and loss."""

import pytest

from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    extend,
    ix,
    load,
    outcomes,
    tables,
    verify_stats,
)
from tests.analysis.test_city_resale_sellonce_replay import LAST as PARENT
from tests.analysis.test_city_resale_sellonce_replay import SHA as PARENT_SHA

LAST = "city-resale-fanbrake-20261216-v1.json"
SHA = "b9f0f3e7444e24f3feabbee6539d1a7450fb6e986d6faef11da752183489f0f8"

from itertools import combinations
from math import fsum
from random import Random


def blocks(seq, width):
    rng = Random(20261216)
    n = len(seq)
    sums = []
    for _ in range(4000):
        chunks = []
        for start in range(0, n, width):
            i = rng.randrange(n)
            chunks.extend((seq + seq)[i : i + min(n - start, width)])
        sums.append(fsum(chunks) / n)
    sums.sort()
    return [sums[99], sums[-101]]


def verify_loss(z, g, labels, moves):
    for group, parts in z["loss"].items():
        windows = g["windows"][0 if group == "primary" else 19 :]
        for name in ("all", "recent", "outside_bj"):
            cities = set(g["groups"][group])
            if name == "outside_bj":
                cities.discard("北京")
            ws = windows[-70:] if name == "recent" else windows
            for a, r in parts[name].items():
                ys = []
                correct = []
                wrong = []
                halves = []
                flips = []
                for w in ws:
                    t = w["origin"]
                    half = flip = 0
                    for k in cities:
                        if a not in moves.get(t, {}).get(k, {}).get("actions", ""):
                            continue
                        f = w["cities"][k]["forecast_pct"]["A"]
                        y = labels[t, k]
                        ys.append(int(y > 0) - int(y < 0))
                        delta = abs(y - f * 0.5) - abs(y - f)
                        half += delta
                        flip += abs(y + f * 0.5) - abs(y - f)
                        (correct if f * y > 0 else wrong).append(delta)
                    halves.append(half / len(cities))
                    flips.append(flip / len(cities))
                assert r["n"] == len(ws) * len(cities)
                assert [ys.count(i) for i in (-1, 0, 1)] == r["truth"]
                assert (len(ys), len(correct)) == (r["triggered"], r["right"])
                for key, v in (
                    ("right_sum", sum(correct)),
                    ("wrong_sum", sum(wrong)),
                    ("half_delta", sum(halves) / len(ws)),
                    ("flip_delta", sum(flips) / len(ws)),
                ):
                    assert abs(r[key] - v) < 1e-8
                if name == "all" and a == "P":
                    for key, path in (
                        ("half", halves),
                        ("flip", flips),
                        (
                            "premium",
                            [b - c for b, c in zip(flips, halves, strict=True)],
                        ),
                    ):
                        for width, ref in zip((12, 24), r[key], strict=True):
                            assert blocks(path, width) == pytest.approx(ref, abs=1e-10)


def context(doc):
    def read(name):
        return load(name, doc["inputs"][name])

    dates, prices = tables(read)
    extend(doc, dates, prices)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    return panel, dates, prices


def check(doc, panel, dates, prices, rebuild):
    for stage, g in panel.items():
        z = doc["publication_proxy"][stage]
        labels = outcomes(stage, g, prices, dates)
        moves = rebuild(stage, g, dates, prices)
        assert moves == z["rows"]
        verify_stats(z, g, labels, moves)
        verify_loss(z, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())


def rebuild(stage, g, dates, prices):
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        m = ix(t) - (2 if stage == "initial" else 1)
        assert (
            ix(w["reference_month"])
            == m
            == max(j for j, d in dates.items() if d <= w["issued_on"])
        )
        past = range(m - 5, m + 1)
        for k, r in w["cities"].items():
            if not all(k in prices.get(i, {}) for i in past):
                continue
            assert max(dates[j] for j in past) <= w["issued_on"]
            h = r["forecast_sign"]["A"]
            edges = []
            for i, j in combinations(past, 2):
                start = h * (prices[i][k] - 1000) - 0.5
                end = h * (prices[j][k] - 1000) + 0.5
                if end + (ix(t) + 1 - j) * (end - start) / (j - i) < -1e-10:
                    edges.append((i, j))
            if len(edges) <= 7:
                continue
            least = min(sum(p not in edge for edge in edges) for p in past)
            speed = prices[m][k] - 1000
            flags = "B" if least < 6 else ("PBC" if h * speed >= 0 else "PBD")
            moves.setdefault(t, {})[k] = {
                "actions": flags,
                "least": least,
                "speed": speed,
                "votes": len(edges),
            }
    return moves


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_fanbrake():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    check(doc, *context(doc), rebuild)
