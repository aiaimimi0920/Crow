"""Audit the fixed jury and its exact finite population comparison by counting subsets."""

from collections import Counter, defaultdict
from functools import lru_cache
from math import comb, fsum

import pytest

from tests.analysis.test_city_resale_fanbrake_replay import context, verify_loss
from tests.analysis.test_city_resale_gjshift_replay import (
    ROOT,
    load,
    outcomes,
    verify_stats,
)
from tests.analysis.test_city_resale_weekisle_replay import LAST as PARENT
from tests.analysis.test_city_resale_weekisle_replay import SHA as PARENT_SHA

LAST = "city-resale-weekjury-20261216-v1.json"
SHA = "6c59de750db3a609dbcd8ffa3db8b5e93e2663fd5c2b4fe8ec696cca0f4c86f0"


@lru_cache(None)
def ways(no, yes):
    groups = [Counter() for _ in range(10)]
    groups[0][0, 0] = 1
    for v in [-1] * no + [1] * yes + [0] * (67 - no - yes):
        for j in range(9, 0, -1):
            for (a, b), count in groups[j - 1].items():
                groups[j][a + int(v < 0), b + int(v > 0)] += count
    assert sum(groups[9].values()) == comb(67, 9)
    sizes = [0] * 4
    for (a, b), n in groups[9].items():
        if a < 5 or no - a >= 30:
            continue
        sizes[0] += n
        if a > 5:
            sizes[1] += n
            if yes - b >= 30:
                sizes[2] += n
                if a == 9:
                    sizes[3] += n
    return sizes


def check(g, z, ten, dates, prices, labels):
    moves = {}
    expected = defaultdict(list)
    for w in g["windows"][19:]:
        t = w["origin"]
        m = max(q for q, d in dates.items() if d <= w["issued_on"])
        calls = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        for k, f in calls.items():
            if f * (prices[m][k] - 1000) <= 0:
                continue
            local = k in g["groups"]["market16"]
            same = {j for j in calls if (j in g["groups"]["market16"]) == local}
            other = set(calls) - same
            oppose = {j for j, v in calls.items() if f * v < 0}
            agree = {j for j, v in calls.items() if f * v > 0}
            a, b, c = len(oppose & same), len(oppose & other), len(agree & other)
            full = a > len(same) // 2
            leave = a >= len(same) // 2
            supports = c > len(other) // 2
            conditions = [
                full and supports,
                leave and b <= len(other) // 2,
                full and b <= len(other) // 2,
                a + 1 == len(same) and supports,
            ]
            action = "".join(
                key for key, ok in zip("PBCD", conditions, strict=True) if ok
            )
            chosen = ""
            kind = None
            if k in ten and len(oppose - ten) < 30:
                n = len(oppose & ten)
                if n >= 5:
                    chosen = "1"
                    kind = "tie" if n == len(agree & ten) else "abstention"
                    if n >= 6:
                        kind = "strict"
                        chosen += "2"
                        if len(agree - ten) > 29:
                            chosen += "34" if n == 9 else "3"
            moves.setdefault(t, {})[k] = {
                "actions": action,
                "kind": kind,
                "reference": w["reference_month"],
                "ten": k in ten,
                "choices": chosen,
                "yes": len(agree) - 1,
                "no": len(oppose),
            }
            y = labels[t, k]
            tag = next(key for key in z["signal"] if k in g["groups"][key])
            expected[tag].append(
                (
                    k in ten,
                    ways(len(oppose), len(agree) - 1),
                    int(f * y < 0) - int(f * y > 0),
                    abs(y + f / 2) - abs(y - f),
                )
            )
    assert moves == z["rows"]
    for tag, rows in expected.items():
        for key in ("same_targets", "random_ten"):
            for i, rec in enumerate(z["signal"][tag][key]):
                selected = [
                    (v[i], n, d)
                    for member, v, n, d in rows
                    if member or key == "random_ten"
                ]
                den = comb(67, 9) if key == "same_targets" else comb(68, 10)
                assert rec["events"] * den == rec["denominator"] * sum(
                    w for w, n, d in selected
                )
                assert rec["net"] * den == rec["denominator"] * sum(
                    w * n for w, n, d in selected
                )
                assert rec["delta"] == pytest.approx(
                    fsum(w * d for w, n, d in selected) / den, abs=1e-8
                )
    verify_stats(z, g, labels, moves)
    verify_loss(z, g, labels, moves)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_weekjury():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    keys = {
        "北京",
        "杭州",
        "南宁",
        "青岛",
        "成都",
        "南京",
        "厦门",
        "韶关",
        "扬州",
        "深圳",
    }
    assert sorted(keys) == doc["ten"]
    panel, dates, prices = context(doc)
    for stage, g in panel.items():
        check(
            g,
            doc["publication_proxy"][stage],
            keys,
            dates,
            prices,
            outcomes(stage, g, prices, dates),
        )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
