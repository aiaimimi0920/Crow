"""Rebuild source calendars, then enumerate months before cities."""

from bisect import bisect_right
from collections import Counter
from datetime import date
from fractions import Fraction
from itertools import combinations, pairwise, product
from math import prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables
from tests.analysis.test_city_resale_pathlocal_replay import LAST as LOCAL
from tests.analysis.test_city_resale_pathmargin_replay import LAST as PARENT
from tests.analysis.test_city_resale_pathmargin_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_pathvolume_replay import ballot, by_date, reports

LAST = "city-resale-pathcross-20261216-v1.json"
SHA = "024f3d06d4aaba6ed5cb4a1e4d8152ccc1820a7a574c2a17c5b9c15eeb0e9545"


def sources(doc, read, windows):
    early, late, full = [reports(doc, k) for k in ("PULSE", "CLOSE", "MONTHLY")]
    stocks = read("city-resale-stockyear-source-20261215-v1.json")["editions"]
    turn = read("city-resale-turnspan-source-20261214-v1.json")["sources"]
    wow = read("city-resale-stockdrain-source-20261215-v1.json")["weekly_wow_pct"]
    gj = [r for r in stocks if r["source"] == "GJ"]
    assert doc["earliest_volume_pdf"] == min(
        *[r["retrieved"] for r in gj],
        *[r["pdf"][0] for r in early + late + full if r.get("pdf")],
    )
    out = {}
    for w in windows:
        t = w["origin"]
        dt = date.fromisoformat(t)
        sel = {}
        kind, key, votes = ballot(t, early, full)
        if votes and kind == "monthly":
            (r,) = [r for r in full if r.get("month") == key]
            sel[kind] = [
                key,
                r["vendor"],
                {k: int(r["rows"][k][1][:-1]) for k in votes},
            ]
        if votes and kind == "weekly":
            (r,) = [r for r in early if r["id"] == key]
            sel[kind] = [key, "wind", {k: r["rows"][k][3] for k in votes}]
        for r in late:
            if r["status"] != "candidate" or ix(t) - ix(r["date"]) != 1:
                continue
            assert by_date(r) <= r["visible"] < t
            vals = {
                k: a
                for k, (_, _, d, a, b) in r["rows"].items()
                if d and d > 0 and None not in (a, b)
            }
            if len(vals) >= 5:
                assert "close" not in sel
                sel["close"] = [r["id"], "wind", vals]
        choices = sorted(
            (r["cover"], r["ready"], r["code"], r)
            for r in gj
            if r["listed"] <= r["ready"] < t
            and ix(t) - ix(r["listed"]) == int(r["listed"][8:] >= "12")
            and 0 <= (dt - date.fromisoformat(r["end"])).days <= 14
        )
        if choices:
            _, _, key, r = choices[-1]
            (f,) = [f for f in turn if f["code"] == key]
            assert f["sha256"] == r["sha256"]
            vals = {k: wow[key][k] for k, a in f["cities"].items() if a[0] > 0}
            if len(vals) >= 5:
                sel["gj"] = [key, r["vendor"], vals]
        if sel:
            out[t] = sel
    assert out == doc["editions"]
    return {k for r in full for k in r.get("rows", {})}


def verify(ref, rows, primary):
    counts = Counter()
    hits = {k: Counter() for k in ("A", "change", "same_vendor_change")}
    linked = overlap = dates = 0
    used = set()
    for i, j in combinations(sorted(rows), 2):
        vi, x = rows[i]
        vj, y = rows[j]
        common = x.keys() & y.keys()
        left = [k for k in common if x[k][0] == 1 and y[k][0] == -1]
        right = [k for k in common if x[k][0] == -1 and y[k][0] == 1]
        if not (left and right):
            continue
        if j - i < 6:
            overlap += len(left) * len(right)
            continue
        used.update((i, j))
        dates += 1
        for a, b in product(left, right):
            counts["/".join(sorted([a, b]))] += 1
            linked += a in primary or b in primary
            for f, name in [(1, "A"), (2, "change")]:
                if x[a][f] is None:
                    continue
                gap = (x[a][f] - y[a][f]) - (x[b][f] - y[b][f])
                key = "positive" if gap > 0 else "negative" if gap < 0 else "tie"
                hits[name][key] += 1
                if f == 2 and vi == vj:
                    hits["same_vendor_change"][key] += 1
    assert ref["n"] == sum(len(v) for _, v in rows.values())
    assert dict(counts) == ref["city_pairs"] and sum(counts.values()) == ref["disjoint"]
    assert (overlap, linked, dates) == (
        ref["overlap"],
        ref["touch_primary"],
        ref["date_pairs"],
    )
    assert (
        sorted(used) == ref["months"]
        and {k: dict(v) for k, v in hits.items()} == ref["signs"]
    )
    months = sorted(used)
    dp = [0]
    for t in months:
        dp.append(max(dp[-1], 1 + dp[bisect_right(months, t - 6)]))
    seq = ref["spaced"]
    assert len(seq) == dp[-1] and set(seq) <= used
    assert all(b - a >= 6 for a, b in pairwise(seq))


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires locally frozen inputs")
def test_independent_cross_replay():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA

    def read(name):
        return load(name, doc["inputs"][name])

    _, prices = tables(read)
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    scored = read(LOCAL)["publication_proxy"]
    universe = sources(doc, read, panel["initial"]["windows"])
    assert len(universe) == 11
    for stage, g in panel.items():
        data = {}
        groups = g["groups"]
        for w, r in zip(g["windows"], scored[stage]["forecasts"], strict=True):
            t = w["origin"]
            assert (
                r["origin"] == t
                and t <= w["issued_on"] < doc["earliest_volume_pdf"][:10]
            )
            i = ix(t)
            for k in r["rows"]:
                f = Fraction(str(w["cities"][k]["forecast_pct"]["A"]))
                y = prod(prices[i + j][k] for j in range(1, 7)) - 10**18
                data[t, k] = (sign(f), int(y > 10**6) - int(y < -(10**6)), f)
        for src, vs in doc["publication_proxy"][stage]["cross"].items():
            for side, h in [("down", -1), ("up", 1)]:
                for group, ref in vs[side].items():
                    rows = {}
                    for (t, k), (s, y, f) in data.items():
                        if s != h or (group != "combined" and k not in groups[group]):
                            continue
                        if src in ("full11", "full68", "history"):
                            if (
                                src != "history"
                                and t < "2021-09-12"
                                or src == "full11"
                                and k not in universe
                            ):
                                continue
                            v = change = None
                        else:
                            _, v, vals = (
                                doc["editions"].get(t, {}).get(src, [None, None, {}])
                            )
                            if k not in vals:
                                continue
                            change = vals[k]
                        rows.setdefault(ix(t), (v, {}))[1][k] = (y, f, change)
                    verify(ref, rows, groups["primary"])
    assert (
        doc["diagnostic_only"]
        and not doc["passed"]
        and doc["verified_forecast_accuracy"] is None
    )
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
