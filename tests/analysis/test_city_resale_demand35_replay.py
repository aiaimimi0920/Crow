"""Reconstruct demand signals from raw columns, independently of the runner."""

import csv
import itertools
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from hashlib import sha256
from math import fsum, log, prod
from pathlib import Path
from statistics import correlation

import pytest

from tests.analysis.test_city_resale_labor_replay import (
    GROUPS,
    LAYER,
    MIRROR,
    ROOT,
    SPAN,
    cap_values,
    check_scores,
    combine,
    context,
    ix,
    load,
    outcomes,
    plans,
    sign,
)

LAST = "city-resale-demand35-20261216-v1.json"
SHA = "6db8eb193b5e56302d46da17d46b87e5ebdfa55a586def3ae7a490efc0f7a904"
SOURCE = "docs/analysis/six-month/ajk-demand35-20261216.csv"
CAT = "docs/analysis/six-month/CITY_SEARCH_PRESSURE_SOURCES_20261213.csv"
HOME = Path(__file__).resolve().parents[2]


def tables(f):
    return list(csv.DictReader((HOME / f).read_text(encoding="utf8").splitlines()))


def inputs():
    book = defaultdict(dict)
    for r in tables(SOURCE):
        book[r["period"]][r["city"]] = [int(r[a]) for a in ("first", "second", "third")]
    assert len(book) == 6 and all(len(b) == 28 for b in book.values())
    return book


def test_versions():
    raw = list(inputs().values())
    _a, b, c, d, e, f = raw

    def same(x, i, y, j):
        return {k for k in x if x[k][i] == y[k][j]}

    # The final pair repeats a reported column, not a forecast and its outcome.
    for x, y in itertools.pairwise(raw[:-1]):
        assert same(x, 1, y, 0) == {"石家庄", "贵阳"}
    assert same(d, 2, e, 1) == {"石家庄", "贵阳"}
    assert len(same(e, 2, f, 1)) == 4 and same(e, 1, f, 0) == e.keys()
    assert len(same(c, 2, d, 1)) == 26
    for x, i, y, j in ((b, 1, c, 0), (c, 1, d, 0), (d, 2, e, 1), (e, 2, f, 1)):
        s = [log(y[k][j] / x[k][i]) for k in x]
        g = [log(y[k][j + 1] / y[k][j]) for k in x]
        assert correlation(s, g) < -0.90


def timeline(g):
    result = {}
    old = [None, "2025-09", "2025-10", "2025-11", "2026-01"]
    for r in tables(CAT)[-6:]:
        p = r["observation_month"]
        w = next(x for x in g["windows"] if ix(x["origin"]) == ix(p) + 1)
        stamp = int(r["url"].split("?")[1][:-4])
        published = max(
            r["listed"],
            r["created"],
            r["modified"],
            str(
                datetime.fromtimestamp(
                    stamp / 1000, timezone(timedelta(hours=8))
                ).date()
            ),
        )
        assert r["downloaded_at"][:10] > w["issued_on"]
        if published < w["issued_on"]:
            result[w["origin"]] = {
                "period": p,
                "available": published,
                "prior": old[len(result)],
            }
        else:
            assert p == "2025-09"
    assert len(result) == 5
    return result


def signals(book, event):
    m = event["period"]
    u = event["prior"]
    j = int(m.startswith("2026"))
    rows = {}
    for k, v in book[m].items():
        p = book[u][k][1 if u in ("2025-09", "2025-10") else 2] if u else None
        rows[k] = (v[j + 1], v[j], p)
    features = {
        k: (Fraction(e, r), Fraction(r, p) if p else None)
        for k, (e, r, p) in rows.items()
    }
    actions = {}
    for k, (e, s) in features.items():
        # The two central order statistics bound the middle 50/50 split.
        a = sum(x < e for x, _ in features.values()) >= 14
        b = s is not None and s > 1 and sum(y < s for _, y in features.values()) >= 14
        actions[k] = {
            (True, True): "PBC",
            (True, False): "C",
            (False, True): "B",
            (False, False): "",
        }[a, b]
    return rows, features, actions


def verify(
    q,
    s,
    events,
    seq,
    issued,
    keys,
    values,
    truth,
    prices,
    dates,
    book,
    *,
    selector=None,
):
    rows = {(r["origin"], r["city"]): r for r in q["ledger"]}
    allkeys = set()
    ranks = {a: [0, 0] for a in ("E", "S", "cap", "cap_with_S")}
    monthly = {}
    for t, event in events.items():
        obs, f, masks = signals(book, event)
        m = ix(t) - (2 if s == "initial" else 1)
        assert dates[m] <= issued[t] < dates[m + 1]
        candidates = [
            k
            for k in keys
            if k in obs and values[t, k]["cap"] < 0 and prices[m][k] <= 1000
        ]
        if selector:
            masks = selector(t, candidates, f, values)
        else:
            budget = sum("P" in masks[k] for k in candidates)
            for k in sorted(candidates, key=lambda k: (abs(values[t, k]["cap"]), k))[
                :budget
            ]:
                masks[k] += "D"
        chosen = [k for k in candidates if "P" in masks[k]]
        up = [k for k in candidates if sign(truth[t, k]) == 1]
        down = [k for k in candidates if sign(truth[t, k]) == -1]
        monthly[t] = [
            len(candidates),
            len(up),
            len(down),
            len(chosen),
            sum(sign(truth[t, k]) for k in chosen),
        ]
        for k in candidates:
            j = t, k
            allkeys.add(j)
            r = rows[j]
            assert (r["est"], r["reported"], r["prior"]) == obs[k]
            assert (
                r["tick"] == prices[m][k]
                and r["issued"] == issued[t]
                and r["stage"] == s
                and ix(r["month"]) == m
            )
            v = values[j]
            assert v["cap"] == r["cap"] and v["R"] == r["R"]
            assert r["actions"] == masks[k] and r["net"] == sign(truth[j])
            assert r["y"] == pytest.approx(truth[j], abs=1e-10)
            assert r["adverse"] == sign(
                prod(2 * prices[i][k] - 1 for i in range(ix(t) + 1, ix(t) + 7))
                - 2000**6
            )
            for arm in masks[k]:
                v[arm] = min(-v["R"] / 2, -v["cap"])
                assert v[arm] == r["value"]
        for a in up:
            for b in down:
                for name, i in (("E", 0), ("S", 1), ("cap", 2), ("cap_with_S", 2)):
                    if name in ("S", "cap_with_S") and not event["prior"]:
                        continue
                    x, y = [(*f[k], values[t, k]["cap"])[i] for k in (a, b)]
                    ranks[name][0] += 1 + sign(x - y)
                    ranks[name][1] += 2
    assert rows.keys() == allkeys and len(rows) == len(q["ledger"])
    assert q["contrast"] == {
        "months": monthly,
        "ranks": ranks,
        "expected": pytest.approx(
            sum((u - d) / n * p for n, u, d, p, _ in monthly.values())
        ),
        "before_six": sum(v[-1] for t, v in monthly.items() if t in seq[:-6]),
    }
    check_scores(q, seq, keys, values, truth, rows)
    for tag, ts in (("all", seq), ("recent", seq[-70:]), ("late", seq[-52:])):
        losses = [
            abs((min(v["P"], -v["P"]) if j in rows else v["cap"]) - truth[j])
            for j, v in values.items()
            if j[0] in ts
        ]
        assert q[tag]["shrink"] == pytest.approx(fsum(losses) / len(losses), abs=1e-10)


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_demand35():
    doc = load(LAST, SHA)
    assert (
        doc["inputs"]["city-resale-labordown-20261216-v1.json"]
        == "6b150e83fbc3d9ea9883b60d8c00a804b9554756532078588487bc16eeea8c6b"
    )
    for name in (SOURCE, CAT):
        assert sha256((HOME / name).read_bytes()).hexdigest() == doc["sources"][name]

    def read(k):
        return load(k, doc["inputs"][k])["publication_proxy"]

    panel, dates, prices = context(doc)
    _, fs = plans(panel, read(LAYER))
    mirror, span = map(read, (MIRROR, SPAN))
    pairs = defaultdict(list)
    results = doc["publication_proxy"]
    book = inputs()
    for s, g in panel.items():
        truth = outcomes(s, g, prices, dates)
        issued = {w["origin"]: w["issued_on"] for w in g["windows"]}
        events = timeline(g)
        assert events == results[s]["timeline"]
        for group in GROUPS:
            keys = g["groups"][group]
            seq = list(issued) if group == "primary" else list(issued)[19:]
            values = cap_values(keys, seq, s, group, fs, mirror, span)
            q = results[s][group]
            verify(q, s, events, seq, issued, keys, values, truth, prices, dates, book)
            pairs[group].extend(q["ledger"])
    for group, rows in pairs.items():
        for z in results.values():
            assert z[group]["paired"] == combine(rows)
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
