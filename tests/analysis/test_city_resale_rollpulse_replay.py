"""Cross-check with fixed index windows and direct contingency tables."""

from collections import Counter, defaultdict
from math import fsum

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_rollcore_replay import LAST as PARENT
from tests.analysis.test_city_resale_rollcore_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_rollcore_replay import skills
from tests.analysis.test_city_resale_rollpath_replay import LAST as PATH
from tests.analysis.test_city_resale_rollpath_replay import SHA as PATH_SHA
from tests.analysis.test_city_resale_rollpath_replay import forecast
from tests.analysis.test_city_resale_turnfern_replay import (
    GROUPS,
    LAYER,
    ROOT,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-rollpulse-20261216-v1.json"
SHA = "01c1a4b248bd447350d2585484f52c77536b10c3f1e991664f0fb559a4b8d703"


def train(s, donors, fs, dates, prices, truth, seq):
    data = {}
    lag = 2 if s == "initial" else 1
    for i in range(19, len(seq) - 1):
        t = seq[i]["origin"]
        m = ix(t) - lag
        batch = data[i] = []
        for k in donors:
            d = sign(fs[s, t, k]["R"])
            if not d:
                continue
            x = (
                d,
                fs[s, t, k]["J"] * d < 0,
                (prices[m][k] - 1000) * d < 0,
                (prices[m][k] * prices[m - 1][k] - 1000000) * d < 0,
                sum((prices[m][j] - 1000) * d < 0 for j in donors if j != k)
                > (len(donors) - 1) / 2,
            )
            batch.append(
                (
                    x,
                    2 * int((prices[ix(t) + 1][k] - 1000) * d < 0),
                    int(truth[t, k] * d < 0),
                )
            )
    out = {}
    for i in range(19 + lag + 18, len(seq)):
        t = seq[i]["origin"]
        quick = range(i - lag - 12, i - lag)
        settled = range(i - lag - 18, i - lag - 6)
        assert len(quick) == len(settled) == 12
        assert all(
            dates[ix(seq[u]["origin"]) + 1] <= seq[i]["issued_on"] for u in quick
        )
        assert ix(seq[settled[-1]]["origin"]) + 6 == ix(t) - lag - 1
        assert all(
            dates[ix(seq[u]["origin"]) + j] < seq[i]["issued_on"]
            for u in settled
            for j in range(1, 7)
        )
        fast = Counter(
            (key, f) for u in quick for x, f, _ in data[u] for key in (x[0], x)
        )
        compare = Counter(
            (key, f) for u in settled for x, f, _ in data[u] for key in (x[0], x)
        )
        slow = Counter(
            (key, f + y)
            for u in range(19, settled.stop)
            for x, f, y in data[u]
            for key in (x[0], x)
        )
        out[t] = (
            fast,
            compare,
            slow,
            seq[quick[-1]]["origin"],
            seq[settled[-1]]["origin"],
        )
    return out


def verify(r, a, tables):
    for j in (
        "state",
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
        "last",
    ):
        assert r[j] == a[j]
    fast, compare, slow, u, v = tables[r["pool"]][r["origin"]]
    assert r["latest"] == u and r["last"] == v
    x = tuple(r["state"])
    d = x[0]
    n = sum(slow[d, j] for j in range(4))
    assert n and r["prior"] == a["p"][0]
    scores = []
    missing = []
    for tab, key in (
        (fast, x),
        (compare, x),
        (fast, (d, False, False, False, False, "new")),
    ):
        z = forecast(tab, slow, key) if tab[d, 0] + tab[d, 2] else None
        missing.append(z is None)
        if z is None:
            scores.append(a["p"][1] if key == x else (slow[d, 1] + slow[d, 3]) / n)
        else:
            scores.append(z[1][0])
            if key == x:
                assert z[1][1] == a["p"][1]
    scores.append(a["p"][1])
    assert r["p"] == scores and r["fallback"] == missing
    assert r["mode"] == ("fallback" if any(missing) else "both")
    assert r["actions"] == "".join(
        a for a, p in zip("PBCD", scores, strict=True) if p > 0.5
    )


def reduction(v, rows, seq):
    assert v["fallback"] == [sum(r["fallback"][j] for r in rows) for j in range(3)]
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
def test_independent_rollpulse():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    assert doc["inputs"][PATH] == PATH_SHA
    parent = load(PATH, PATH_SHA)["publication_proxy"]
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
