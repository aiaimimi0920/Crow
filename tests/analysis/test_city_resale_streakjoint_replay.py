"""Validate outcomes, edition pairs and synchronized block draws from source prices."""

from collections import Counter
from math import fsum
from random import Random

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_streaklayer_replay import LAST as PARENT
from tests.analysis.test_city_resale_streaklayer_replay import SHA as PARENT_SHA

LAST = "city-resale-streakjoint-20261216-v2.json"
SHA = "cc2bdcc6a677e0c87a4bec0471255469193a6833e16b33e5ee42c9bfdb413544"


def check_draws(vectors, w, result, cities):
    n = len(vectors)
    rng = Random(20261216)
    blocks = {}
    for width in (w, n % w):
        for start in range(n):
            chunk = [vectors[(start + i) % n] for i in range(width)]
            blocks[start, width] = [fsum(x) for x in zip(*chunk, strict=True)]
    count = 0
    draws = []
    for _ in range(4000):
        chosen = [blocks[rng.randrange(n), min(n - i, w)] for i in range(0, n, w)]
        row = [
            fsum(v) / n * (1 if i % 2 else 100 / cities)
            for i, v in enumerate(zip(*chosen, strict=True))
        ]
        count += int(all(x > 0 for x in row[::2]) and all(x <= 0 for x in row[1::2]))
        draws.append(row + [sum(x) / len(x) for x in [row[::2], row[1::2]]])
    assert result["joint"] == count
    for i, series in enumerate(zip(*draws, strict=True)):
        lo, hi = result["bands"][i // 2][i % 2]
        ordered = sorted(series)
        assert [lo, hi] == pytest.approx([ordered[99], ordered[-101]], abs=1e-8)


def check_months(rows, q):
    def check(flat, r):
        assert len(flat) == r["n"]
        assert sum(x[0] for x in flat) == r["net"]
        assert sum(x[0] > 0 for x in flat) == r["saved"]
        assert sum(x[0] < 0 for x in flat) == r["lost"]
        assert [sum(bool(x[j]) for x in flat) for j in (2, 3)] == r["coverage"]
        assert [sum(x[0] for x in flat if x[4] == v) for v in (-1, 0, 1)] == r[
            "by_truth"
        ]
        assert fsum(x[1] for x in flat) / len(flat) == pytest.approx(
            r["mae_change"], abs=1e-8
        )

    flat = [x for batch in rows for x in batch]
    check(flat, q)
    check([x for batch in rows[-70:] for x in batch], q["recent"])
    net = [sum(x[0] for x in batch) for batch in rows]
    assert [sum(net[j::6]) for j in range(6)] == q["phases"]
    assert (
        min(sum(net[:j] + net[j + 24 :]) for j in range(len(rows) - 23)) == q["drop_24"]
    )
    assert (
        min(sum(net) - sum(x[0] for x in v) for v in zip(*rows, strict=True))
        == q["drop_city"]
    )
    return [
        (v, fsum(r[1] for r in batch) / len(batch))
        for v, batch in zip(net, rows, strict=True)
    ]


def plans(panel, parent):
    events = []
    calls = {}
    for stage in ("initial", "revision"):
        rows = parent[stage]["rows"]
        for w in panel[stage]["windows"]:
            t = w["origin"]
            for k, c in w["cities"].items():
                f = c["forecast_pct"]
                active = "B" in rows.get(t, {}).get(k, {}).get("actions", "")
                r = f["A"] * (-0.5 if active else 1)
                v = calls[stage, t, k] = {**f, "R": r}
                if stage == "revision":
                    a = calls["initial", t, k]["R"]
                    keep = sign(a) == sign(f["J"]) and sign(r) * sign(a) == -1
                    v["H"] = a if keep else r
                    v["M"] = sign(v["H"]) * abs(r) if keep else r
                    if keep:
                        events.append([t, k, a, r, f["J"]])
    return events, calls


def verify(group, name, report, panel, calls, labels):
    keys = panel["initial"]["groups"][group]
    stages = ("initial", "revision") if name in ("J", "A") else ("revision",)
    a, b = {"J": "RJ", "A": "RA", "H": "HR", "magnitude": "HM"}[name]
    differences = []
    vectors = []
    for stage in stages:
        rows = []
        for w in panel[stage]["windows"][0 if group == "primary" else 19 :]:
            t = w["origin"]
            batch = []
            for k in keys:
                v = calls[stage, t, k]
                y = labels[t, k]
                new, old = sign(v[a]), sign(v[b])
                gain = int(new == sign(y)) - int(old == sign(y))
                batch.append((gain, abs(v[a] - y) - abs(v[b] - y), new, old, sign(y)))
            rows.append(batch)
        differences.append([x[0] for batch in rows for x in batch])
        vectors.append(check_months(rows, report[stage]))
    if len(stages) == 2:
        c = Counter(zip(*differences, strict=True))
        assert report["both"] == {
            "saved": c[1, 1],
            "lost": c[-1, -1],
            "opposite": c[1, -1] + c[-1, 1],
        }
    series = [sum(v, ()) for v in zip(*vectors, strict=True)]
    for w, q in report["blocks"].items():
        check_draws(series, int(w), q, len(keys))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_streakjoint():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    panel, dates, prices = context(doc)
    events, calls = plans(panel, load(PARENT, PARENT_SHA)["publication_proxy"])
    z = doc["publication_proxy"]["paired"]
    assert events == z["events"]
    labels = outcomes("initial", panel["initial"], prices, dates)
    assert labels == outcomes("revision", panel["revision"], prices, dates)
    for group, results in z["groups"].items():
        for name, report in results.items():
            verify(group, name, report, panel, calls, labels)
    assert [
        (k, a) for k, g in z["groups"].items() for a, v in g.items() if v["stable"]
    ] == [("primary", "J")]
    assert not any(z["checks"].values())
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
