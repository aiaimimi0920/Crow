"""Direct date-index windows; recompute within-stratum skill via covariance."""

from collections import Counter, defaultdict
from math import fsum
from statistics import mean

import pytest

from tests.analysis.test_city_resale_bearpath_replay import combine
from tests.analysis.test_city_resale_bearvintage_replay import check_scores
from tests.analysis.test_city_resale_rollpath_replay import LAST as PARENT
from tests.analysis.test_city_resale_rollpath_replay import SHA as PARENT_SHA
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

LAST = "city-resale-rollcore-20261216-v1.json"
SHA = "7a3e521200c4536bdfa5efa0a66449e6143749a2db818bd7c81f56e1e89f869d"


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
                    2 * int(fs[s, seq[i + 1]["origin"], k]["R"] * d < 0),
                    int(truth[t, k] * d < 0),
                )
            )
    out = {}
    for i in range(19 + lag + 18, len(seq)):
        t = seq[i]["origin"]
        quick = range(i - 12, i)
        settled = range(i - lag - 18, i - lag - 6)
        assert len(quick) == len(settled) == 12
        assert seq[quick[-1] + 1]["issued_on"] == seq[i]["issued_on"]
        assert ix(seq[settled[-1]]["origin"]) + 6 == ix(t) - lag - 1
        assert all(
            dates[ix(seq[u]["origin"]) + j] < seq[i]["issued_on"]
            for u in settled
            for j in range(1, 7)
        )
        fast = Counter(
            (key, f) for u in quick for x, f, _ in data[u] for key in (x[0], x)
        )
        slow = Counter(
            (key, f + y) for u in settled for x, f, y in data[u] for key in (x[0], x)
        )
        out[t] = fast, slow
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
    ):
        assert r[j] == a[j]
    fast, slow = tables[r["pool"]][r["origin"]]
    x = tuple(r["state"])
    d = x[0]
    n = sum(slow[d, j] for j in range(4))
    if not n or not fast[d, 0] + fast[d, 2]:
        assert r["mode"] == "empty" and not r["p"] and not r["actions"]
        return
    w = slow[d, 1] + slow[d, 3]
    result = forecast(fast, slow, x)
    if result is None:
        assert r["mode"] == "single"
        numer = (slow[x, 1] + slow[x, 3]) * n + 6 * w
        denom = (sum(slow[x, j] for j in range(4)) + 6) * n
        flags = "PB" if numer * 2 > denom else ""
        p = [numer / denom] * 2
    else:
        assert r["mode"] == "both"
        flags = result[0].rstrip("CD")
        p = result[1][:2]
    assert r["p"] == p + [w / n, a["p"][0]]
    assert r["actions"] == flags + ("C" if w * 2 > n else "") + (
        "D" if "P" in a["actions"] else ""
    )


def skills(v, rows):
    q = v["study"]
    assert Counter(r["mode"] for r in rows) == q["modes"]
    data = [r for r in rows if r["p"]]
    assert len(data) == q["n"]
    assert q["zero"] == mean(r["net"] > 0 for r in data)
    groups = defaultdict(list)
    for r in data:
        groups[r["origin"], r["h"], r["pool"]].append(r)
    for i, a in enumerate("PBCD"):
        z = q[a]
        assert z["mean"] == pytest.approx(mean(r["p"][i] for r in data))
        assert z["brier"] == pytest.approx(
            mean((r["p"][i] - (r["net"] > 0)) ** 2 for r in data)
        )
        active = [r for r in data if a in r["actions"]]
        assert z["half"] == pytest.approx(fsum(r["half"] for r in active))
        audit = v["audit"][a]
        assert audit["n"] == len(active)
        for j in ("adverse", "net"):
            assert audit[j] == sum(r[j] for r in active)
        values = defaultdict(list)
        savings = []
        for (t, _, _), batch in groups.items():
            center = mean(r["p"][i] for r in batch)
            for r in batch:
                p = r["p"][i]
                savings.append((p - center) * (2 * (r["net"] > 0) - p - center))
                if r["net"] > 0:
                    for b in batch:
                        if b["net"] <= 0:
                            values[t].append(
                                0.5 if p == b["p"][i] else int(p > b["p"][i])
                            )
        all_scores = [x for batch in values.values() for x in batch]
        assert z["months"] == len(values) and z["pairs"] == len(all_scores)
        assert (z["wins"], z["ties"]) == (all_scores.count(1), all_scores.count(0.5))
        assert z["pair"] == mean(all_scores)
        assert z["month"] == mean(map(mean, values.values()))
        assert z["reduction"] == pytest.approx(fsum(savings), abs=1e-12)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_rollcore():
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
                skills(q[tag], [r for (t, k), r in rows.items() if t >= seq[-n]])
    for group, z in pairs.items():
        for g in results.values():
            assert g[group]["paired"] == combine(z)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
