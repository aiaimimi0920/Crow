"""Shared-shock stress for the frozen union, not a significance or tuning tool."""

from collections import defaultdict

import numpy as np

from . import city_resale_majorityshift as wave
from .city_reversal_metrics import paired

ARMS = wave.ARMS
PAIRS = wave.PAIRS
COLUMNS = ["N", "fund", "price", "both", "fund_only", "price_only", "union", *"BCYPHR"]
UNION = COLUMNS.index("union")


def replay(windows, clock, book, ids, train):
    rows = wave.replay(windows, clock, book, ids, train)
    if book[0][0] == "initial":
        for w in rows:
            for k, c in w["cities"].items():
                c["cohort"] = ids[k]
    return rows


def contributions(c):
    tag = c["source_pair"]
    f = c["forecast_sign"]
    net = c["observed_sign"] * f["A"]
    return (
        np.array(
            [
                0,
                tag != "price",
                tag != "fund",
                tag == "both",
                tag == "fund",
                tag == "price",
                1,
                *(f[a] == f["A"] for a in "BCYPHR"),
            ],
            dtype=np.int64,
        )
        * net
    )


def episodes(active):
    groups = []
    for i in active:
        if not groups or i - groups[-1][-1] >= 6:
            groups.append([])
        groups[-1].append(i)
    return groups


def flips(blocks):
    count = len(blocks)
    if count > 20:
        return None
    target = blocks[:, UNION].sum()
    n = 2**count
    single = any_arm = 0
    for start in range(0, n, 4096):
        ids = np.arange(start, min(start + 4096, n))[:, None]
        signs = 1 - 2 * ((ids >> np.arange(count)) & 1)
        values = signs @ blocks
        single += int((values[:, UNION] >= target).sum())
        any_arm += int((values.max(axis=1) >= target).sum())
    return {"draws": n, "union": single, "maximum": any_arm}


def pressure(monthly, by_city, groups):
    blocks = np.array([monthly[g].sum(axis=0) for g in groups], dtype=np.int64).reshape(
        -1, len(COLUMNS)
    )
    cities = np.array([by_city[g].sum(axis=0) for g in groups], dtype=np.int64).reshape(
        -1, by_city.shape[1]
    )
    totals = by_city.sum(axis=0)
    net = int(totals.sum())
    if (
        not np.array_equal(cities.sum(axis=1), blocks[:, UNION])
        or blocks[:, UNION].sum() != net
    ):
        raise ValueError("unmatched calendar blocks")
    worst = (
        net - int((totals[None, :] + blocks[:, UNION, None] - cities).max())
        if groups
        else net
    )
    return {
        "blocks": blocks.tolist(),
        "joint_min": worst,
        "without_block": net - int(blocks[:, UNION].max()) if groups else net,
        "tail": flips(blocks),
    }


def assess(rows, keys):
    n = len(rows)
    monthly = np.zeros((n, len(COLUMNS)), dtype=np.int64)
    by_city = np.zeros((n, len(keys)), dtype=np.int64)
    active = set()
    cities = {}
    for j, k in enumerate(keys):
        cells = [w["cities"][k] for w in rows]
        changed = 0
        for i, c in enumerate(cells):
            if c["source_pair"]:
                v = contributions(c)
                monthly[i] += v
                by_city[i, j] = v[UNION]
                active.add(i)
                changed += 1
        cities[k] = {**paired(cells, "A", "N"), "actions": changed}
    totals = by_city.sum(axis=0)
    result = {
        "cities": cities,
        "without_city": int(totals.sum() - totals.max()),
        "net": int(totals.sum()),
        "sums": dict(zip(COLUMNS, monthly.sum(axis=0).tolist(), strict=True)),
    }
    if n == 156:
        years = [list(range(i, i + 12)) for i in range(0, n, 12)]
        layouts = {
            "annual": years,
            "last_short": [years[i] + years[i + 1] for i in range(0, 12, 2)]
            + years[-1:],
            "first_short": years[:1]
            + [years[i] + years[i + 1] for i in range(1, 13, 2)],
        }
    elif n == 70:
        layouts = {}
    else:
        raise ValueError("unexpected review length")
    layouts["episodes"] = episodes(sorted(active))
    result["stress"] = {
        tag: pressure(monthly, by_city, groups) for tag, groups in layouts.items()
    }
    return result


def audit(rows):
    a = wave.audit(rows)
    relevant = [w for w in rows if w["origin"] >= "2013-05-01"]
    cs = relevant[0]["cities"]
    if "cohort" not in next(iter(cs.values())):
        return a
    groups = defaultdict(list)
    for k, c in cs.items():
        groups[c["cohort"]].append(k)
    a["combined"] = assess(relevant, sorted(cs))
    if len(groups) == 5:
        a["panels"] = {
            name: assess(relevant, sorted(keys)) for name, keys in groups.items()
        }
    return a


def extra_checks(stats, transfer, checks):
    return wave.extra_checks(stats, transfer, checks)


def verify(initial):
    wave.verify(initial)
    checks = initial["checks"]
    for g in (initial["results"] | initial["transfer"]).values():
        for period in ("all", "recent"):
            z = g[period]
            sums = z["audit"]["combined"]["sums"]
            if (
                any(sums[a] != z["pairs"][a + "-N"]["net"] for a in "BCYPHR")
                or sums["union"] != z["pairs"]["A-N"]["net"]
            ):
                raise ValueError("stress controls changed")
    a = initial["results"]["joint"]["all"]["audit"]
    for name, q in (a["panels"] | {"joint": a["combined"]}).items():
        checks[name + "_cohort_net"] = q["net"] > 0
        checks[name + "_without_city_episode"] = (
            min(q["without_city"], q["stress"]["episodes"]["joint_min"]) > 0
        )
        for layout in ("annual", "last_short", "first_short"):
            v = q["stress"][layout]["tail"]
            checks[name + "_max_" + layout] = 20 * v["maximum"] <= v["draws"]
