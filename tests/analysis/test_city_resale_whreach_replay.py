"""Direct reconstruction from two district tables, including the conditional counts."""

import csv
from calendar import monthrange
from datetime import date
from fractions import Fraction as Q
from hashlib import sha256
from itertools import product
from math import ceil, floor, fsum, prod

import pytest

from tests.analysis.test_city_resale_gtv_replay import (
    ROOT,
    context,
    ix,
    load,
    outcomes,
    sign,
)
from tests.analysis.test_city_resale_landentry_replay import check_stats, sheet
from tests.analysis.test_city_resale_streakjoint_replay import plans
from tests.analysis.test_city_resale_streaklayer_replay import LAST as LAYER
from tests.analysis.test_city_resale_whmix_replay import LAST as PARENT
from tests.analysis.test_city_resale_whmix_replay import SHA as PARENT_SHA
from tests.analysis.test_city_resale_whmix_replay import SHEET, radius

LAST = "city-resale-whreach-20261216-v1.json"
SHA = "7736c7746b52208724bd44c10e7bff5de0c85a01a43e416fde336cfb92ddac49"


def tables(doc):
    def read(name):
        key = "docs/analysis/six-month/" + name + ".csv"
        raw = (ROOT.parents[1] / key).read_bytes()
        assert sha256(raw).hexdigest() == doc["sources"][key]
        return list(csv.DictReader(raw.decode().splitlines()))

    def data(name):
        return load(name, doc["inputs"][name])["sources"]

    area = {r["month"]: r for r in read("CITY_RESALE_UNITMIX_GZ_20261215")}
    books = {"广州": {}, "武汉": {}}

    def day(s):
        return date.fromisoformat(s).toordinal()

    for r in read("CITY_REGISTERED_GZ_SOURCES_20261213"):
        m = r["month"]
        a = area.get(m)
        span = day(r["end"]) - day(r["start"]) + 1
        keys = list(r)[6:17]
        counts = [(int(r[k]), int(a[k])) for k in keys] if a else []
        books["广州"][ix(m)] = (
            day(r["public_by_day"]),
            r["end"].endswith("-25"),
            span,
            counts,
            (int(r["units"]), int(a["合计"]) if a else None),
            m,
            m != "2021-12" and bool(a),
        )
    for r in data("city-wuhan-district-source-20261213-v1.json"):
        m = r["month"]
        days = monthrange(*map(int, m.split("-")))[1]
        keys = sorted(r["values"])
        pairs = [r["values"][k] for k in keys]
        total = tuple(map(sum, zip(*pairs, strict=True)))
        books["武汉"][ix(m)] = (day(r["by"]), keys, days, pairs, total, m, r["usable"])
    sales = {
        r["observation_month"]: r["sales"]["area_10k_m2"]
        for r in data("wuhan-residential-briefs-20261213-v1.json")
    }
    return books, sales


def split(r, point, amount):
    n, area = point
    candidates = []
    for s in r["shares"]:
        left, right = [(Q(s) + d * radius(s)) * n / 100 for d in (-1, 1)]
        candidates.append(range(ceil(left), floor(right) + 1))
    totals = []
    for a, b, c in product(*candidates[:3]):
        if n - a - b - c in candidates[-1]:
            totals.append(a + b)
    aligns = abs(Q(area, 1000000) - Q(amount)) <= radius(amount)
    pre = "含预签约" in r["scope"]
    interval = [min(totals), max(totals)] if totals and aligns and not pre else None
    return {
        "solutions": len(totals),
        "n": n,
        "area": aligns,
        "pre": pre,
        "range": interval,
    }


def check_split(info, book, wh, sales, cut, q):
    i = ix(info["month"])
    items = [book[i - 1], book[i]]
    ready = all(r[0] < cut and r[-1] for r in items)
    assert q["available"] == ready
    if not ready:
        return
    a, b = [split(wh[r[5]], r[4], sales[r[5]]) for r in items]
    assert (a, b) == (q["before"], q["after"])
    assert q["small_mix"] == (info["shares"] == "++--")
    assert q["higher_total"] == (a["n"] < b["n"])
    assert q["increased"] == (
        b["range"][0] > a["range"][1] if a["range"] and b["range"] else None
    )


def marks(a, b):
    def compare(x, y):
        (n, u), (m, v) = x, y
        up = Q(m, b[2]) > Q(n, a[2])
        if not n or not m:
            return up, 0
        diff = Q(v, m) - Q(u, n)
        return up, sign(diff) if abs(diff) > Q(1, 2 * m) + Q(1, 2 * n) else 0

    up, city = compare(a[4], b[4])
    votes = [compare(x, y) for x, y in zip(a[3], b[3], strict=True)]
    ns, nl = votes.count((True, -1)), votes.count((True, 1))
    ng = sum(v[0] for v in votes)
    number = len(votes)
    flags = ""
    if up:
        if ns > number // 2:
            flags += "P"
        if city < 0:
            flags += "B"
        if nl > number // 2:
            flags += "C"
        if ng > number // 2:
            flags += "D"
    return {
        "month": b[5],
        "up": up,
        "city": city,
        "districts": number,
        "small": ns,
        "large": nl,
        "growing": ng,
        "flags": flags,
    }


def verify(stage, g, z, old, delay, books, sales, wh, forecasts, labels, prices):
    selected = {}
    seen = {k: set() for k in books}
    for w in g["windows"]:
        t = w["origin"]
        cut = date.fromisoformat(w["issued_on"]).toordinal() - delay
        for k, book in books.items():
            r = z["states"][t][k]
            original = old[t][k]
            if k == "武汉" and original["source"] == "used":
                check_split(original, book, wh, sales, cut, r["reconciliation"])
            i = next(
                (x for x in (ix(t) - 1, ix(t) - 2) if x in book and book[x][0] < cut),
                None,
            )
            if i is None or i - 1 not in book or i in seen[k]:
                assert r["source"] != "used"
                continue
            a, b = book[i - 1], book[i]
            if a[0] >= cut or a[1] != b[1] or not (a[-1] and b[-1]):
                assert r["source"] != "used"
                continue
            seen[k].add(i)
            assert r["source"] == "used"
            assert marks(a, b).items() <= r.items()
            if forecasts[stage, t, k]["R"] < 0:
                selected[t, k] = r["flags"]
    for name, q in z["groups"].items():
        for row in q["ledger"]:
            t, k = row["origin"], row["city"]
            assert k in g["groups"][name]
            assert selected.pop((t, k)) == row["actions"]
            y = labels[t, k]
            x = forecasts[stage, t, k]["R"]
            assert sign(y) == row["net"]
            assert (
                sign(prod(2 * prices[ix(t) + j][k] - 1 for j in range(1, 7)) - 2000**6)
                == row["adverse"]
            )
            assert row["delta"] == pytest.approx(abs(y + x / 2) - abs(y - x), abs=1e-8)
        for arm in "PBCD":
            rows = [r for r in q["ledger"] if arm in r["actions"]]
            check_stats(rows, q["audit"][arm])
            cuts = ["2020-12"] if name == "primary" else ["2026-01", "2026-02"]
            check_stats(
                [
                    r
                    for r in rows
                    if all(abs(ix(r["origin"]) - ix(m)) >= 6 for m in cuts)
                ],
                q["excluding"][arm],
            )
            for tag, i in (("all", 0 if name == "primary" else 19), ("recent", -70)):
                start = g["windows"][i]["origin"]
                subset = [r for r in rows if r["origin"] >= start]
                s = q[tag]["scores"]
                assert s[arm]["coverage"] == s["R"]["coverage"]
                assert s[arm]["hits"] - s["R"]["hits"] == sum(v["net"] for v in subset)
                assert s[arm]["mae"] - s["R"]["mae"] == pytest.approx(
                    fsum(v["delta"] for v in subset) / q[tag]["n"], abs=1e-9
                )
    assert not selected


@pytest.mark.skipif(not (ROOT / LAST).exists(), reason="requires sealed receipt")
def test_independent_whreach():
    doc = load(LAST, SHA)
    assert doc["inputs"][PARENT] == PARENT_SHA
    prev = load(PARENT, PARENT_SHA)["publication_proxy"]
    wh = sheet(doc, SHEET)["reports"]
    books, sales = tables(doc)
    panel, dates, prices = context(doc)
    _, forecasts = plans(panel, load(LAYER, doc["inputs"][LAYER])["publication_proxy"])
    for stage, g in panel.items():
        labels = outcomes(stage, g, prices, dates)
        for delay in (0, 7):
            verify(
                stage,
                g,
                doc["publication_proxy"][stage][str(delay)],
                prev[stage][str(delay)]["states"],
                delay,
                books,
                sales,
                wh,
                forecasts,
                labels,
                prices,
            )
    assert not doc["passed"] and doc["verified_forecast_accuracy"] is None
    assert not any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
