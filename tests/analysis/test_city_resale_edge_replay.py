"""Second implementation from immutable monthly tables, independent of study code."""

import json
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256
from math import fsum, prod
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2] / "artifacts" / "analysis"
LAST = "city-resale-edgespan-20261216-v1.json"
DIGEST = "ebcc042de5065dee2d6297f8c8fdd973bb0c45b5ca44c8639824c4fb4fc2b3d2"
ECHO = "city-resale-edgeecho-20261216-v1.json"
ECHO_SHA = "cc707b091f0b1cc9b05376b0de412afd892e3467f0de3adedca4c98ecb682629"
ARMS = "PBCD"


def load(name, digest):
    data = (ROOT / name).read_bytes()
    assert sha256(data).hexdigest() == digest
    return json.loads(data)


def ix(s):
    return int(s[:4]) * 12 + int(s[5:7]) - 1


def sign(x):
    return int(x > 1e-10) - int(x < -1e-10)


def tables(read):
    values = defaultdict(dict)
    dates = {}
    for r in read("city-direction-20261212-v1.json")["sources"]:
        m = ix(r["observation_month"])
        if m >= ix("2013-01"):
            continue
        dates[m] = r["public_by_day"]
        values[m].update({k: round(v * 10) for k, v in r["city_indices"].items()})
    for key in ("dual-source", "reference"):
        for r in read(f"city-resale-{key}-20261213-v1.json")["sources"]:
            m = ix(r["observation_month"])
            assert dates.setdefault(m, r["public_by_day"]) == r["public_by_day"]
            values[m].update({k: v[0] for k, v in r["ticks"].items()})
    repair = read("city-resale-repair-20261214-v1.json")["tables"]["III"]["changes"]
    values[ix("2015-09")] = {k: v["cn"][0] for k, v in repair.items()}
    return dates, values


def masks(votes, layer, groups, data, k, h):
    if votes[k] != (h, h):
        return "", "", None
    ids = {j for j in groups["other48"] if j != k and votes[j][0] == h}
    flipped = {j for j in ids if votes[j][1] == -h}

    def majority(cities, yes=flipped):
        return len(cities) > 3 and len(cities & yes) > len(cities - yes)

    b, c = (majority(ids & set(groups[name])) for name in ("donors", "external"))
    cast = (b and c, b, c, majority(ids))
    strong, weak, short = set(), set(), set()
    if data:
        for j in ids:
            signs = [h * sign(x - y) for x, y in zip(data[j], data[k], strict=True)]
            if max(signs) > 0 and min(signs) >= 0:
                strong.add(j)
            if min(signs) < 0 and max(signs) <= 0:
                weak.add(j)
            if max(signs[:2]) > 0 and min(signs[:2]) >= 0:
                short.add(j)
    continued = {j for j in flipped if layer[j] == [h] + [-h] * 6}
    front = (
        majority(strong),
        majority(weak),
        majority(short),
        majority(strong, continued),
    )
    rate = Fraction(len(strong & flipped), len(strong)) if len(strong) >= 4 else None
    return *(
        "".join(a for a, f in zip(ARMS, flags, strict=True) if f)
        for flags in (cast, front)
    ), rate


def sales_signal(sales, votes, day):
    if votes["S"] or not votes["C"] or votes["C"] != votes["W"]:
        return None
    now = max((i for i, r in sales.items() if r["public_by_day"] < day), default=-1)
    if now < ix(day) - 2:
        return None

    def change(n):
        if now // 12 != (now - n) // 12 or now - n < ix("2023-04") <= now:
            return None
        if any(
            i not in sales or sales[i]["public_by_day"] >= day
            for i in range(now - n, now + 1)
        ):
            return None
        delta = [
            sales[now][a] - sales[now - n][a]
            for a in ("residential_yoy_tenths", "mortgage_yoy_tenths")
        ]
        return next((d for d in (-1, 1) if all(x * d >= 2 for x in delta)), 0)

    if change(1) != 0:
        return None
    return votes["C"], change(2), change(3)


def sales_flags(info, h, ticks):
    if not info or h != -info[0]:
        return ""
    l = [Fraction(t * 2 - h, 2000) for t in ticks[:3]]
    r = [Fraction(t * 2 + h, 2000) for t in ticks[3:]]
    slow = h * (prod(r) / prod(l) - 1) < 0
    return "".join(
        a
        for a, f in zip(
            ARMS,
            (
                slow and info[1] == -h,
                info[1] == -h,
                slow and info[1] is not None,
                slow and info[2] == -h,
            ),
            strict=True,
        )
        if f
    )


def attribution(board, early, v, votes, y, financial, q):
    if not early:
        return
    k = early["city"]
    path = [votes[k][0], v, *board[k], votes[k][1]]
    assert (
        "".join(a for a, x in zip("SVUQTDZXNL", path, strict=True) if x == 1)
        == early["bulls"]
    )
    if path[0] == 1 and path[2] == 1 and all(x < 1 for x in path[3:]):
        branch = "macro" if financial["balance"] > 0 else "local"
        if branch == "macro":
            assert set(financial["votes"].values()) == {-1}
        q[branch].update(n=1, net=-sign(y))


def verify(stage, source, twin, rebase, finance, panels, tables, sales):
    dates, prices = tables
    groups = source["groups"]
    ledger = [
        {
            (r["origin"], r["city"]): r["actions"]
            for key in ("joint", "market16")
            for r in g["audit"][key]["ledger"]
        }
        for g in panels
    ]
    early = {(r["origin"], r["city"]): r for r in panels[0]["path"]["ledger"]}
    q = defaultdict(Counter)
    ages = {}
    excluded = {
        i + j
        for i in range(ix("2014-01"), ix("2023-08") + 1)
        if i // 12 in (2014, 2021) or i >= ix("2023-05")
        for j in range(1, 7)
    }
    bins = defaultdict(list)
    thresholds = defaultdict(Counter)
    rows = 0
    for i, w in enumerate(source["windows"]):
        day = w["issued_on"]
        t = ix(w["origin"])
        m = max(x for x, d in dates.items() if d <= day)
        assert t == ix("2011-10") + i and ix(w["reference_month"]) == m == t - (
            2 if stage == "initial" else 1
        )
        assert day == (w["origin"] if stage == "initial" else dates[m])
        ends = range(t + 1, t + 7)
        assert min(dates[e] for e in ends) > day
        outside = excluded.isdisjoint(ends)
        votes = {
            k: tuple(sign(c["forecast_pct"][a]) for a in "TL")
            for k, c in twin["windows"][i]["cities"].items()
        }
        macro = finance[stage]["windows"][i]
        assert macro["issued_on"] == day
        signal = sales_signal(sales, macro["votes"], day)
        assert bool(signal) == (w["origin"] in panels[2]["signals"])
        if i >= 19:
            pools = [set(groups[key]) for key in ("joint", "market16")]
            down = {j for j, c in w["cities"].items() if c["forecast_pct"]["J"] < 0}
            board = {
                k: [sign(c["forecast_pct"][a]) for a in "UQTDZXN"]
                for panel in rebase.values()
                for k, c in panel[stage]["windows"][i - 175]["cities"].items()
            }
            balance = sum(sign(prices[m][k] - 1000) for k in pools[1])
            data = {}
            if all(
                w["cities"].keys() <= prices[x].keys() for x in range(m - 11, m + 1)
            ):
                data = {
                    j: [prod(prices[m - a][j] for a in range(n)) for n in (1, 3, 12)]
                    for j in votes
                }
        for k, r in w["cities"].items():
            rows += 1
            key = w["origin"], k
            f = r["forecast_pct"]
            h = sign(f["A"])
            y = (prod(prices[e][k] for e in ends) - 10**18) / 10**16
            assert abs(y - r["observed_pct"]) < 1e-10
            a = b = c = ""
            if i >= 19:
                all_down = all(
                    len((p - {k}) & down) > len(p - {k} - down) for p in pools
                )
                ages[k] = ages.get(k, 1000) + 1 if all_down else 0
                expected = (
                    k in pools[0]
                    and 0 < ages[k] <= 3
                    and not (ix("2022-12") <= t <= ix("2024-01"))
                )
                assert expected == (key in early)
                if expected:
                    local = sign(prod(prices[m - j][k] for j in range(3)) - 10**9)
                    last = sign(prices[m][k] - 1000)
                    v = -local if local * last < 0 else local
                    if (
                        v
                        and sum(sign(prices[m][j] - 1000) == -v for j in pools[1]) >= 11
                    ):
                        v = -v
                    attribution(
                        board,
                        early.pop(key),
                        v,
                        votes,
                        y,
                        {"balance": balance, "votes": macro["votes"]},
                        q,
                    )
                if h and f["J"] == f["A"]:
                    a, b, ratio = masks(votes, board, groups, data, k, h)
                    if outside and ratio is not None:
                        name = next(
                            key
                            for key in ("primary", "other48", "market16")
                            if k in groups[key]
                        )
                        thresholds[name][ratio] -= h * sign(y)
                    if signal:
                        c = sales_flags(
                            signal, h, [prices[x][k] for x in range(m - 5, m + 1)]
                        )
            for j, flags in enumerate((a, b, c)):
                assert ledger[j].pop(key, "") == flags
                for arm in "JAPBCD":
                    x = (
                        f[arm]
                        if arm in "JA"
                        else -f["A"] / 2
                        if arm in flags
                        else f["A"]
                    )
                    record = (int(sign(x) == sign(y)), int(bool(sign(x))), abs(x - y))
                    for name, members in groups.items():
                        if k not in members or (i < 19 and name != "primary"):
                            continue
                        for period, include in (
                            ("all", True),
                            ("recent", i >= 105),
                            ("outside", outside),
                        ):
                            if include:
                                bins[j, name, period, arm].append(record)
    assert rows == 10684 and not early and not any(ledger)
    for branch, counts in q.items():
        assert all(panels[1]["q_path"][branch][k] == v for k, v in counts.items())
    for (j, key, period, arm), items in bins.items():
        g = panels[j]
        stats = g["audit" if period == "outside" else "results"][key][period]
        z = stats["scores"][arm]
        hits, coverage, errors = zip(*items, strict=True)
        assert (len(items), sum(hits), sum(coverage)) == (
            stats["n"],
            z["hits"],
            z["directional_n"],
        )
        assert abs(fsum(errors) / len(items) - z["mae_pp"]) < 1e-10
    return list(thresholds.values())


@pytest.mark.skipif(
    not (ROOT / LAST).exists(), reason="requires local frozen study receipts"
)
def test_independent_edge_replay():
    last = load(LAST, DIGEST)

    def read(name):
        return load(name, last["inputs"][name])

    reports = [
        read(f"city-resale-{key}-20261216-v1.json") for key in ("edgecast", "edgefront")
    ] + [last]
    source = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    twin = read("city-resale-votetwin-20261215-v1.json")["publication_proxy"]
    rebase = read("city-resale-rebase-20261214-v1.json")["publication_proxy"]
    finance = read("city-scenario-shift-20261213-v1.json")["publication_proxy"][
        "primary"
    ]
    sales = {
        ix(r["observation_month"]): r
        for r in read("city-pressure-gap-20261213-v1.json")["sales_sources"]
    }
    prices = tables(read)
    hist = []
    for stage in ("initial", "revision"):
        panels = [r["publication_proxy"][stage] for r in reports]
        hist.extend(
            verify(
                stage,
                source[stage],
                twin[stage],
                rebase,
                finance,
                panels,
                prices,
                sales,
            )
        )
    assert len(hist) == 6
    levels = set().union(*hist)
    best = max(
        min(sum(n for val, n in row.items() if val >= cut) for row in hist)
        for cut in levels | {2}
    )
    assert reports[1]["post_hoc_ceiling"] == {
        "levels": len(levels),
        "best_min_net": best,
    }


def independent_scale(prices, month, others, k, v):
    result = dict.fromkeys(ARMS, v)
    h = sign(v)
    q = [prices[month - i][k] - 1000 for i in range(3)]
    if (
        not h
        or sum(q)
        or not any(q)
        or not all(others <= prices[x].keys() for x in range(month - 5, month + 1))
    ):
        return result
    ticks = [prices[x][k] for x in range(month - 5, month + 1)]
    returns = [
        prod(prices[x][j] for x in range(month - 5, month + 1)) - 10**18
        for j in others - {k}
    ]

    def center(values):
        seq = sorted(values)
        return (seq[len(seq) // 2] + seq[(len(seq) - 1) // 2]) / 2

    vote = sign(center(returns))
    scale = center(map(abs, returns)) / 2e16
    if vote == -h and h * (prod(2 * x + h for x in ticks) - 2000**6) < 0:
        result["P"] = -v / 2
    result["B"] = h * max(abs(v), scale)
    result["C"] = result["B"] if vote == h else v
    result["D"] = h * max(abs(v), 0.3)
    return result


def independent_echo(prices, m, k, v, old):
    calls = dict.fromkeys(ARMS, v)
    if sign(old) * sign(v) < 0:
        ticks = [prices[m - i][k] for i in range(3)]
        if sum(ticks) == 3000 and max(ticks) > 1000:
            calls["P"] = -v / 2
        lo, hi = [prod(2 * x + a for x in ticks) for a in (-1, 1)]
        calls["B"] = calls["C" if lo <= 2000**3 <= hi else "D"] = -v / 2
    return calls


@pytest.mark.skipif(
    not (ROOT / ECHO).exists(), reason="requires local frozen study receipts"
)
def test_independent_scale_echo():
    echo = load(ECHO, ECHO_SHA)

    def read(name):
        return load(name, echo["inputs"][name])

    scale = read("city-resale-edgescale-20261216-v1.json")
    source = read("city-resale-dissentrank-20261216-v1.json")["publication_proxy"]
    _, prices = tables(read)
    for stage, g in source.items():
        stats = defaultdict(list)
        risks = defaultdict(list)
        groups = g["groups"]
        others = set(groups["other48"])
        for i, w in enumerate(g["windows"]):
            t, m = ix(w["origin"]), ix(w["reference_month"])
            prior = {}
            if i >= 19 and stage == "initial":
                prev = source["revision"]["windows"][i - 1]
                assert (
                    prev["reference_month"] == w["reference_month"]
                    and prev["issued_on"] < w["issued_on"]
                )
                prior = prev["cities"]
            for k, c in w["cities"].items():
                y = (prod(prices[t + x][k] for x in range(1, 7)) - 10**18) / 10**16
                v = c["forecast_pct"]["A"]
                old = prior[k]["forecast_pct"]["A"] if k in prior else 0
                x = (
                    independent_scale(prices, m, others, k, v)
                    if i >= 19
                    else dict.fromkeys(ARMS, v)
                )
                z = independent_echo(prices, m, k, v, old)
                for key, members in groups.items():
                    if k not in members or (i < 19 and key != "primary"):
                        continue
                    if v * old > 0 and v != x["B"]:
                        risks[key].append(
                            (abs(x["B"] - y) - abs(v - y), sign(v) == sign(y))
                        )
                    for j, policy in enumerate((x, z)):
                        omit = (
                            ix("2013-08") <= t <= ix("2015-05")
                            or ix("2020-08") <= t <= ix("2022-05")
                            or ix("2022-12") <= t <= ix("2024-01")
                            or (j and t // 12 == 2018)
                        )
                        for arm, value in policy.items():
                            score = (
                                int(sign(value) == sign(y)),
                                int(bool(sign(value))),
                                abs(value - y),
                            )
                            for tag, keep in (
                                ("all", True),
                                ("recent", i >= 105),
                                ("outside", not omit),
                            ):
                                if keep:
                                    stats[j, key, tag, arm].append(score)
        for (j, key, tag, arm), seq in stats.items():
            obj = (scale, echo)[j]["publication_proxy"][stage]
            z = obj["audit" if tag == "outside" else "results"][key][tag]
            h, n, e = zip(*seq, strict=True)
            a = z["scores"][arm]
            assert (
                z["n"] == len(seq)
                and a["hits"] == sum(h)
                and a["directional_n"] == sum(n)
            )
            assert abs(a["mae_pp"] - fsum(e) / len(seq)) < 1e-10
        if stage == "initial":
            for key in groups:
                guard = echo["publication_proxy"][stage]["audit"][key]["risk"]["guard"]
                assert guard["n"] == len(risks[key])
                for field, keep in (("hit_delta", True), ("miss_delta", False)):
                    assert (
                        abs(
                            guard[field] - fsum(x for x, ok in risks[key] if ok == keep)
                        )
                        < 1e-10
                    )
