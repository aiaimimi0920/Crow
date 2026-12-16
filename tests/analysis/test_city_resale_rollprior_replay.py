"""Check the smoothed contrasts with integer posterior masses."""

from collections import Counter, defaultdict
from fractions import Fraction
from math import fsum

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_rollcore_replay import skills
from tests.analysis.test_city_resale_rollpulse_replay import LAST as PARENT
from tests.analysis.test_city_resale_rollpulse_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_rollpulse_replay import train
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
)

LAST = "city-resale-rollprior-20261216-v1.json"
SHA = "7fcd30bf895ec45588d3f2d1fe95e216625d8aa0372e640ed6dd5a5a3751797d"


def verify(r, a, tables):
    for j in (
        "origin",
        "city",
        "issued",
        "month",
        "R",
        "h",
        "net",
        "adverse",
        "half",
        "delta",
        "stage",
        "mode",
        "prior",
    ):
        assert r[j] == a[j]
    fast, _, slow, _, _ = tables[r["pool"]][r["origin"]]
    x = tuple(a["state"])
    d = x[0]
    n = fast[x, 0] + fast[x, 2]
    e = fast[x, 2]
    h = fast[d, 2]
    total = h + fast[d, 0]
    assert r["counts"] == [total, h, n, e]
    base = sum(slow[d, i] for i in range(4))
    m = [slow[x, i] * base + 6 * slow[d, i] for i in range(4)]
    p = Fraction(m[2] + m[3], sum(m))
    direct = Fraction(m[1] + m[3], sum(m))
    diff = Fraction(m[3], m[2] + m[3]) - Fraction(m[1], m[0] + m[1]) if 0 < p < 1 else 0
    local = e - n * p
    pool = h - total * p
    change = [
        local,
        local + 6 * pool / total if total else 0,
        local + 6 * pool / (total + 6),
        0,
    ]
    scores = [direct + diff * v / (n + 6) for v in change]
    assert r["p"] == list(map(float, scores))
    assert r["actions"] == "".join(
        j for j, v in zip("PBCD", scores, strict=True) if 2 * v > 1
    )
    assert r["p"][1] == a["p"][0] and r["p"][3] == a["p"][3]


def split(v, rows):
    counters = defaultdict(Counter)
    for r in rows:
        n = r["counts"][0]
        arm = ("neither", "removed", "added", "both")[
            2 * ("P" in r["actions"]) + ("B" in r["actions"])
        ]
        seen = r["city"] == "北京" and r["origin"] >= "2022" and "B" in r["actions"]
        for j in (
            "large" if n > 6 else "small" if n else "none",
            "seen" if seen else "outside",
        ):
            counters[j][arm, r["net"]] += 1
    for k, z in v["parts"].items():
        for arm, counts in z.items():
            assert counts == [counters[k][arm, y] for y in (1, -1, 0)]


def reduction(v, rows, seq):
    split(v, rows)
    for j in ("B", "prior"):
        by_time = defaultdict(list)
        for r in rows:
            p = r["p"][0]
            b = r["p"][1] if j == "B" else r["prior"]
            by_time[ix(r["origin"])].append((b - p) * (b + p - 2 * (r["net"] > 0)))
        total = fsum(fsum(z) for z in by_time.values())
        worst = min(
            [total]
            + [
                fsum(fsum(z) for t, z in by_time.items() if not start <= t < start + 6)
                for start in range(ix(seq[0]) - 5, ix(seq[-1]) + 1)
            ]
        )
        assert v["advantage"][j] == pytest.approx([total, worst], abs=1e-12)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_rollprior():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    parent = load(PARENT, PARENT_SHA)["publication_proxy"]
    panel, dates, prices = context(doc)
    _, fs = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        pool = sorted(g["groups"]["other48"])
        folds = {
            str(j): [k for i, k in enumerate(pool) if i % 3 != j] for j in range(3)
        }
        folds["full"] = pool
        tables = {
            name: train(s, donors, fs, dates, prices, truth, g["windows"])
            for name, donors in folds.items()
        }
        for group in GROUPS:
            keys = g["groups"][group]
            q = results[s][group]
            rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
            for r, a in zip(q["ledger"], parent[s][group]["ledger"], strict=True):
                k = r["city"]
                assert r["pool"] == (str(pool.index(k) % 3) if k in pool else "full")
                verify(r, a, tables)
            pairs[group].extend(rows.values())
            seq = [w["origin"] for w in g["windows"]]
            for tag, n in (
                ("all", 175 if group == "primary" else 156),
                ("recent", 70),
                ("late", 52),
            ):
                check_scores(q[tag], keys, seq[-n:], fs, s, truth, rows)
                part = [r for (t, k), r in rows.items() if t >= seq[-n]]
                skills(q[tag], part)
                reduction(q[tag], part, seq[-n:])
    for group, z in pairs.items():
        for g in results.values():
            assert g[group]["paired"] == combine(z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
