"""Rebuild four origin experiments from upstream issues and dated tables."""

import csv
from collections import Counter, defaultdict
from hashlib import sha256
from math import fsum, prod

import pytest

from tests.analysis.test_city_resale_edge_replay import ROOT, ix, load, sign, tables

NAME = "city-resale-origintwin-20261216-v1.json"
SHA = "414ae43528bc0a2ecd308772033a9a399f042b9db2245beaddbf3465b8a75900"


def paths(read, panel):
    def book(stem):
        return read("city-resale-" + stem + ".json")["publication_proxy"]

    start = book("bandbreak-20261214-v2")
    bridge = book("bandbridge-20261214-v1")
    zone = book("jointguard-20261214-v1")
    sale = book("selldown-20261215-v1")
    leader = book("leaderbase-20261215-v1")
    result = {}
    for stage, g in panel.items():
        for group, section in (("joint", "results"), ("market16", "transfer")):
            ledger = start[stage][section][group]["all"]["audit"]["ledger"]
            x = set()
            if stage == "revision":
                x = {
                    (t, k)
                    for t, k, v in bridge[stage]["results"][group]["all"]["audit"][
                        "ledger"
                    ]
                    if v != "veto"
                }
            z = {
                (r[3], r[2])
                for r in zone[stage]["results"][group]["all"]["audit"]["ledger"]
            }
            b = {
                (r["origin"], r["city"]): sign(r["forecast"]["B"])
                for r in sale[stage]["results"][group]["ledger"]
            }
            l = {
                (r["origin"], r["city"])
                for r in leader[stage]["results"][group]["ledger"]
                if "L" in r["flags"]
            }
            for w, (t, calls) in zip(g["windows"][19:], ledger, strict=True):
                assert w["origin"] == t and calls.keys() == set(g["groups"][group])
                for city, (n, u) in calls.items():
                    f = w["cities"][city]["forecast_pct"]
                    key = (t, city)
                    v = sign(u) * (-1 if key in x else 1)
                    q = -1 if key in z else v
                    s = b.get(key, q)
                    end = 1 if key in l else s
                    assert n == f["N"] and end == sign(f["L"])
                    result[stage, ix(t), city] = (
                        sign(n),
                        sign(u),
                        v,
                        q,
                        s,
                        end,
                        sign(f["J"]),
                        sign(f["A"]),
                    )
    return result


def funding(reports, m, day):
    available = {j for j, r in reports.items() if r["public_by_day"] < day}
    if max(available, default=-1) != m or m - 1 not in available or m % 12 == 0:
        return 0, None
    pair = [reports[m - i] for i in (0, 1)]
    changes = []
    for key in ("deposit", "residential", "mortgage", "starts"):
        a, b = [
            r["residential_supply"][key][1]
            if key == "starts"
            else r[key + "_yoy_tenths"]
            for r in pair
        ]
        if None in (a, b):
            return 0, None
        changes.append(a - b)
    h = int(min(changes[:3]) >= 2) - int(max(changes[:3]) <= -2)
    return h, max(r["public_by_day"] for r in pair)


def compare(old, new):
    if old[0] != new[0] or old[5] * new[5] != -1 or old[7] * new[7] != -1:
        return None
    same = [x == y for x, y in zip(old, new, strict=True)]
    j = max(i for i in range(6) if same[i]) + 1
    if j in (2, 3):
        return "PBC" if old[5] == old[7] else "BC"
    return "CD" if j == 1 else "C"


def plans(stage, t, k, path, ticks, flow, day, early_day):
    p = path[stage, t, k]
    late = stage == "initial"
    prev = t - int(late)
    first = path["initial", prev, k][0]
    old = path["revision", prev, k]
    trace = compare(old, p) if late else None
    pulse = clock = None
    n = p[0]
    if n and set(p[1:]) == {-n}:
        kind = "revision"
        if late:
            funded = flow == first == -n
            held = old[0] == n and old[1] == -n
            assert funded or held
            kind = "both" if funded and held else "fund" if funded else "hold"
        flags = "D"
        if n * (ticks[0] - 1000) > 0:
            flags = "BD"
            if ticks[1] is not None and n * (ticks[0] - ticks[1]) >= 2:
                flags = "BCD"
                if ticks[2] is not None and n * (ticks[0] - ticks[2]) >= 2:
                    flags = "PBCD"
        pulse = flags, kind
    flip = first != 0 and old[0] == old[1] == old[-1] == -first
    if late and pulse and pulse[1] == "fund":
        clock = (
            ("D" if not flip else "PBD") if day < early_day else ("BC" if flip else "")
        )
    if not late and flip and flow == first:
        clock = "BC" if first * (ticks[0] - 1000) >= 0 else "BD"
    return trace, pulse, clock


def twin_actions(ticks, n):
    def local(q):
        x = sign(prod(q) - 10**9)
        return sign(q[-1] - 1000) if x and q[-1] != 1000 else x

    before, after = local(ticks[:-1]), local(ticks[1:])
    if after != n:
        return "D" if after else ""
    return {n: "PB", 0: "B", -n: "BC"}[before]


def verify_cohorts(read, panel, records, result):
    base = read("city-resale-bandbreak-20261214-v2.json")["publication_proxy"]
    for group, rows in result["ledger"].items():
        section = "results" if group == "joint" else "transfer"
        initial, revision = [
            base[s][section][group]["all"]["audit"]["ledger"]
            for s in ("initial", "revision")
        ]
        expected = {}
        for i, w in enumerate(panel["initial"]["windows"][20:]):
            t = w["origin"]
            assert initial[i + 1][0] == t and revision[i][0] == initial[i][0]
            h, date = funding(records, ix(t) - 2, t)
            if not h:
                continue
            for city, values in initial[i + 1][1].items():
                if sign(initial[i][1][city][0]) != h:
                    continue
                if list(map(sign, revision[i][1][city] + values)) == [-h, -h, -h, h]:
                    expected[t, city] = (
                        -h,
                        date,
                        -h * w["cities"][city]["observed_sign"],
                    )
        assert len(rows) == len(expected)
        assert {
            (r["origin"], r["city"]): (r["side"], r["released"], r["net"]) for r in rows
        } == expected


def score(panel, studies, path, records, series, stage):
    dates, values = series
    g = panel[stage]
    groups = g["groups"]
    banned = {
        j + h
        for j in range(ix("2014-01"), ix("2023-08") + 1)
        if j // 12 in (2014, 2018, 2021) or j >= ix("2023-05")
        for h in range(1, 7)
    }
    ledgers = [
        {
            (r["origin"], r["city"]): r
            for group in ("joint", "market16")
            for r in z["audit"][group]["ledger"]
        }
        for z in studies
    ]
    totals = defaultdict(list)
    checks = Counter()
    late = stage == "initial"
    for i, w in enumerate(g["windows"]):
        t, m = ix(w["origin"]), ix(w["reference_month"])
        day = w["issued_on"]
        assert t - m == 1 + late and max(j for j, v in dates.items() if v <= day) == m
        assert day == (w["origin"] if late else dates[m])
        flow, published = funding(records, m, day)
        outside = banned.isdisjoint(range(t + 1, t + 7))
        for k, c in w["cities"].items():
            checks["rows"] += 1
            f = c["forecast_pct"]["A"]
            ticks = [values[m - lag].get(k) for lag in (0, 3, 12)]
            a, b, d = (None, None, None)
            if i >= 19 + late:
                a, b, d = plans(stage, t, k, path, ticks, flow, published, dates[m])
            target = [values[t + h][k] for h in range(1, 7)]
            y = (prod(target) - 10**18) / 10**16
            assert abs(y - c["observed_pct"]) < 1e-10
            twin = None
            if b:
                q = [values[j][k] for j in range(m - 3, m + 1)]
                twin = twin_actions(q, -sign(f))
            for j, flags in enumerate((a, b and b[0], d, twin)):
                if flags is not None:
                    r = ledgers[j].pop((w["origin"], k))
                    assert flags == r["actions"] and r["net"] == -sign(f) * sign(y)
                    middle = prod(target[:-1])
                    assert r["shared"] == sign(middle - 10**15)
                    assert r["previous"] == sign(middle * values[t][k] - 10**18)
                    assert r["adverse"] == -sign(f) * sign(
                        prod(2 * x + sign(f) for x in target) - 2000**6
                    )
                    if j == 1:
                        assert (r["kind"], r["prices"]) == (b[1], ticks)
                    if j == 2:
                        assert r["flow_day"] == published and r["early_day"] == dates[m]
                    if j == 3:
                        assert r["prices"] == q
                for arm in "PBCD":
                    x = -f / 2 if flags and arm in flags else f
                    row = (sign(x) == sign(y), bool(sign(x)), abs(x - y))
                    for group, keys in groups.items():
                        if k not in keys or (i < 19 and group != "primary"):
                            continue
                        for tag, use in (
                            ("outside", outside),
                            ("all", True),
                            ("recent", i >= 105),
                        ):
                            if use:
                                totals[j, group, tag, arm].append(row)
    assert checks["rows"] == 10684 and not any(ledgers)
    for (j, group, tag, arm), rows in totals.items():
        z = studies[j]["audit" if tag == "outside" else "results"][group][tag]
        v = z["scores"][arm]
        hits, coverage, errors = zip(*rows, strict=True)
        assert (z["n"], v["hits"], v["directional_n"]) == (
            len(rows),
            sum(hits),
            sum(coverage),
        )
        assert abs(v["mae_pp"] - fsum(errors) / len(rows)) < 1e-10


@pytest.mark.skipif(not (ROOT / NAME).exists(), reason="requires local study receipts")
def test_independent_origin_replay():
    last = load(NAME, SHA)

    def read(name):
        return load(name, last["inputs"][name])

    series = tables(read)
    # The annual comparison in early 2014 reaches beyond the 2013 common panel.
    key = "docs/analysis/six-month/CITY_EARLY_CROSS_SOURCES_20261213.csv"
    raw = (ROOT.parents[1] / key).read_bytes()
    assert sha256(raw).hexdigest() == last["sources"][key]
    for row in csv.DictReader(raw.decode("utf-8").splitlines()):
        m = ix(row["month"])
        assert series[0][m] == row["public_by_day"]
        for city in list(row)[5:]:
            assert series[1][m].setdefault(city, int(row[city])) == int(row[city])
    records = {
        ix(r["observation_month"]): r
        for r in read("city-resale-pipeline-source-20261214-v1.json")["sources"]
    }
    panel = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    studies = [
        read(f"city-resale-origin{key}-20261216-v1.json")
        for key in ("trace", "pulse", "clock")
    ] + [last]
    verify_cohorts(read, panel, records, last["at_u"])
    path = paths(read, panel)
    for doc in studies:
        assert doc["verified_forecast_accuracy"] is None and not doc["passed"]
        assert not any(
            v["windows"] for g in doc["retrieval"].values() for v in g.values()
        )
    for stage in panel:
        score(
            panel,
            [r["publication_proxy"][stage] for r in studies],
            path,
            records,
            series,
            stage,
        )
