"""Direct reconstruction by dated lookup and fraction comparisons."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from itertools import product

import pytest

from tests.analysis.test_city_resale_baseweek_replay import LAST as PARENT
from tests.analysis.test_city_resale_baseweek_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_baseweek_replay import archive, decisions
from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_mtdpace_replay import checks, reports

LAST = "city-resale-weekclock-20261216-v1.json"
SHA = "8476701a131b9185e1108f5ad1211e1e10d161c149bffcaa163e4c0c0db22779"


def bounds(a, b):
    v = [Fraction(2 * a + x, 2 * b + y) for x, y in product((-1, 1), repeat=2)]
    return min(v), max(v)


def matches(a, b, p):
    if not a or not b:
        return None
    low, high = bounds(a, b)
    return max(100 * (low - 1), Fraction(2 * p - 1, 2)) <= min(
        100 * (high - 1), Fraction(2 * p + 1, 2)
    )


def lookup(index, quality, combined):
    by_key = {
        (date.fromisoformat(d).toordinal(), v): code
        for code, (d, _, v, _) in index.items()
    }
    audits = {}
    for c, (d, by, v, rows) in index.items():
        current = audits[c] = {"rows": {}}
        for n, key in [(7, "week"), (364, "year")]:
            p = by_key.get((date.fromisoformat(d).toordinal() - n, v))
            if not p or index[p][1] >= by:
                continue
            current[key] = p
            old, _, _, cities = index[p]
            for k in rows.keys() & cities.keys():
                q = current["rows"].setdefault(k, {})
                q[key + "_clean"] = all(not quality[j][k]["reject"] for j in (c, p))
                (a, g), (x, r, *_), w = rows[k]
                (b, _), (y, *_), _ = cities[k]
                if n == 7:
                    q["wow"] = matches(x, y, w)
                else:
                    q["yoy"] = matches(x, y, r)
                    q["pair"] = combined[c].get(k, {}).get("aligned")
                    if old[5:7] == d[5:7]:
                        q.update(
                            mtd=matches(a, b, g), shift=int(old[-2:]) - int(d[-2:])
                        )
    return audits


def ranking(quartet, quality, index):
    cities = set.intersection(*(set(index[c][3]) for c in quartet))
    pool = defaultdict(list)
    for k in cities:
        if any(quality[c][k]["reject"] for c in quartet):
            continue
        for c, q in zip(quartet[:2], quartet[2:], strict=True):
            a, r = index[c][3][k][1][:2]
            b = index[q][3][k][1][0]
            pool[k].append(
                (bounds(a, b), (Fraction(199 + 2 * r, 200), Fraction(201 + 2 * r, 200)))
            )
    result = {k: [] for k in pool}
    for k, r in pool.items():
        for h in (-1, 1):
            arms = ""
            for arm in "PBCD":
                ok = True
                for leg in [1] if arm == "D" else [0, 1]:
                    i = int(arm == "B")
                    point = r[leg][i][int(h > 0)]
                    ok &= h * point < h
                    if arm != "C":
                        votes = [
                            h * point < h * other[leg][i][int(h < 0)]
                            for j, other in pool.items()
                            if k != j
                        ]
                        ok &= sum(votes) >= max(2, len(votes) // 2 + 1)
                if ok:
                    arms += arm
            result[k].append(arms)
    return result


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_weekclock():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    index = reports(doc, lambda name: load(name, doc["inputs"][name]))
    info = archive(index)
    quality = checks(index)
    actual = lookup(index, quality, info)
    assert actual == doc["comparisons"]
    pools = {}
    for c, r in actual.items():
        if "year" not in r or "week" not in r:
            continue
        a = r["week"]
        if "year" not in actual[a]:
            continue
        codes = [a, c, actual[a]["year"], r["year"]]
        pools[c] = {"codes": codes, "arms": ranking(codes, quality, index)}
    assert pools == doc["pools"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        z = doc["publication_proxy"][stage]
        for lag, q in [(0, z), (7, z["delayed"])]:
            moves = decisions(index, info, g, dates, prices, lag)
            for w in g["windows"]:
                t = w["origin"]
                for k, r in moves.get(t, {}).items():
                    c = r["code"]
                    entry = moves[t][k] = {"code": c, "actions": ""}
                    if c not in pools or k not in pools[c]["arms"]:
                        continue
                    f = w["cities"][k]["forecast_pct"]["A"]
                    for code in pools[c]["codes"]:
                        assert (
                            date.fromisoformat(w["issued_on"])
                            - date.fromisoformat(index[code][1])
                        ).days > lag
                    entry.update(
                        n=len(pools[c]["arms"]), actions=pools[c]["arms"][k][int(f > 0)]
                    )
            assert moves == q["rows"]
            verify_stats(q, g, labels, moves)
            if not lag:
                verify_loss(q, g, labels, moves)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
