"""Independently enumerate rounded feasible areas and recompute matched calls."""

from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction
from itertools import product
from math import prod
from statistics import mean

import pytest

from tests.analysis.test_city_resale_bankstep_replay import LAST as PARENT
from tests.analysis.test_city_resale_bankstep_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    ix,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_mtdpace_replay import checks, reports

LAST = "city-resale-baseweek-20261216-v1.json"
SHA = "b269f3937896e49a92968971d20a5ee74234e7d44b8bb788175ef608323ce93b"


def feasible(first, last, combined):
    # The polygon is bounded by u,v,u+v with integer bounds in half units.
    # A ratio of two positive linear functions has extrema at vertices.
    (a, x), (b, y), (c, z) = first, last, combined
    if min(a, b, c) <= 0 or min(x, y, z) <= -100:
        return False
    values = []
    for i, j in product((-1, 0, 1), repeat=2):
        u, v = 2 * a + i, 2 * b + j
        if abs(u + v - 2 * c) > 1:
            continue
        for e, f in product((-1, 1), repeat=2):
            base = Fraction(200 * u, 200 + 2 * x + e) + Fraction(
                200 * v, 200 + 2 * y + f
            )
            values.append(100 * (Fraction(u + v, base) - 1))
    return (
        bool(values)
        and min(values) <= z + Fraction(1, 2)
        and max(values) >= z - Fraction(1, 2)
    )


def archive(index):
    quality = checks(index)
    data = {}
    for code, (d, _, _, cities) in index.items():
        group = data[code] = {}
        if int(d[-2:]) < 14:
            continue
        for k, r in quality[code].items():
            q = r["prev"]
            if not q or r["reject"] or r["extra"] or r["prev_failed"]:
                continue
            if (date.fromisoformat(d) - date.fromisoformat(index[q][0])).days != 7:
                continue
            old = index[q][3][k][0]
            m, w, _ = cities[k]
            group[k] = {
                "previous": q,
                "rates": [old[1], w[1]],
                "aligned": feasible(old, w[:2], m),
            }
    return data


def decisions(index, archive, g, dates, prices, lag):
    keys = set().union(*(set(d[-1]) for d in index.values()))
    moves = {}
    for w in g["windows"]:
        t = w["origin"]
        m = max(q for q, d in dates.items() if d <= w["issued_on"])
        valid = sorted(
            (d, b, c)
            for c, (d, b, _, _) in index.items()
            if ix(d) == ix(t) - 1
            and int(d[-2:]) >= 14
            and date.fromisoformat(b) + timedelta(days=lag)
            < date.fromisoformat(w["issued_on"])
        )
        code = valid[-1][2] if valid else None
        for h in (1, -1):
            names = [
                k
                for k in keys.intersection(w["cities"])
                if w["cities"][k]["forecast_pct"]["A"] * h > 0
                and (prices[m][k] - 1000) * h > 0
            ]
            for k in names:
                moves.setdefault(t, {})[k] = {
                    "code": code,
                    "actions": "",
                    **archive.get(code, {}).get(k, {}),
                }
            for arm in "PBCD":
                available = {
                    k: [-h * v for v in archive[code][k]["rates"]]
                    for k in names
                    if k in archive.get(code, {})
                    and (arm == "B" or archive[code][k]["aligned"])
                }
                for k, v in available.items():
                    if v[1] <= 0 or (arm != "C" and v[0] <= 0):
                        continue
                    other = [q for j, q in available.items() if j != k]
                    if arm != "D" and (
                        len(other) < 2
                        or v[1] - 1 <= max(x[1] for x in other)
                        or (arm != "C" and v[0] - 1 <= max(x[0] for x in other))
                    ):
                        continue
                    moves[t][k]["actions"] += arm
    return moves


def matched(z, moves, g, prices, labels):
    def sign(v):
        return int(v > 0) - int(v < 0)

    for key, cut in [("all", ""), ("later", "2023-03")]:
        pool = defaultdict(list)
        counts = defaultdict(list)
        for w in g["windows"]:
            t = w["origin"]
            if t < cut:
                continue
            for k, r in moves.get(t, {}).items():
                f = w["cities"][k]["forecast_pct"]["A"]
                h = sign(f)
                ends = [
                    prod(2 * prices[ix(t) + i][k] + e for i in range(1, 7)) - 2000**6
                    for e in (-1, 1)
                ]
                sure = ends[0] * ends[1] > 0
                miss = f * labels[t, k] < 0
                for tag in z["signal"]:
                    if k in g["groups"][tag] and (
                        tag == "primary" or t >= g["windows"][19]["origin"]
                    ):
                        for name, ok in (
                            ("eligible", True),
                            ("report_selected", bool(r["code"])),
                            ("paired", "rates" in r),
                            ("aligned", r.get("aligned")),
                        ):
                            if ok:
                                counts[tag, name].append(
                                    (1, miss, not miss, miss and sure)
                                )
                if r.get("aligned") and sure:
                    pool[t, r["code"], h].append(
                        (miss, [-h * x for x in r["rates"]], abs(f))
                    )
        for tag, v in z["signal"].items():
            for name, data in v[key].items():
                assert data == [sum(x[i] for x in counts[tag, name]) for i in range(4)]
        expected = {}
        for ident, vals in pool.items():
            results = []
            for (bad, x, f), (good, y, l) in product(vals, repeat=2):
                if not bad or good:
                    continue
                a, b = [
                    sign(v - w) if abs(v - w) > 1 else 0
                    for v, w in zip(x, y, strict=True)
                ]
                results.append([a, b, a if a == b else 0, sign(l - f)])
            if results:
                expected[ident] = (
                    len(results),
                    [
                        [col.count(1), col.count(-1)]
                        for col in zip(*results, strict=True)
                    ],
                )
        summary = z["pairs"][key]
        assert {
            (r["origin"], r["code"], r["h"]): (r["n"], r["wins"])
            for r in summary["groups"]
        } == expected
        assert summary["n"] == sum(n for n, _ in expected.values())
        for i, v in enumerate(summary["rank"]):
            nets = [(r[i][0] - r[i][1]) / n for n, r in expected.values()]
            assert v["edge"] == (mean(nets) if nets else None)


def later(z, moves, g, labels):
    for tag in z["signal"]:
        for arm, stats in z["results"][tag]["later"]["scores"].items():
            pairs = []
            for w in g["windows"]:
                t = w["origin"]
                if t < "2023-03":
                    continue
                for k in g["groups"][tag]:
                    f = w["cities"][k]["forecast_pct"]["A"]
                    if arm in moves.get(t, {}).get(k, {}).get("actions", ""):
                        f *= -0.5
                    pairs.append((f, labels[t, k]))
            assert sum(x * y > 0 for x, y in pairs) == stats["hits"]
            assert sum(x != 0 for x, y in pairs) == stats["directional_n"]
            assert mean(abs(x - y) for x, y in pairs) == pytest.approx(
                stats["mae_pp"], abs=1e-10
            )


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_baseweek():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    index = reports(doc, lambda name: load(name, doc["inputs"][name]))
    info = archive(index)
    assert info == doc["report_pairs"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, q in [(0, z), (7, z["delayed"])]:
            moves = decisions(index, info, g, dates, prices, lag)
            assert moves == q["rows"]
            verify_stats(q, g, labels, moves)
            matched(q, moves, g, prices, labels)
            if not lag:
                verify_loss(q, g, labels, moves)
                later(q, moves, g, labels)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
