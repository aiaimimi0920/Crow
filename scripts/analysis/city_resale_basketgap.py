"""Enumerate fixed city baskets without re-training or changing any calls."""

from itertools import combinations
from math import fsum, prod

import numpy as np

from .city_resale_flatfill import history

ARMS = "MNLJ"
STAGES = ("initial", "revision")


def records(windows, cal, lag):
    series: dict[str, list] = {}
    for w in windows:
        months = history(cal, w, lag)
        for k, c in w["cities"].items():
            delta = prod(cal[q][1][k] for q in months) - 10**9
            calls = [(int(delta > 0) - int(delta < 0), delta / 10**7)]
            calls.extend((c["forecast_sign"][a], c["forecast_pct"][a]) for a in "NLJ")
            y, v = c["observed_sign"], c["observed_pct"]
            row = [
                [s == y, s != 0, abs(p - v), s != y and abs(v) >= 1] for s, p in calls
            ]
            series.setdefault(k, []).append(row)
    return series


def combine(series, names, start, end):
    table = []
    for k in names:
        seq = series[k][start:end]
        if len(seq) != end - start:
            raise ValueError("missing common origin")
        table.append(
            [[fsum(col) for col in zip(*rows, strict=True)] for rows in zip(*seq)]
        )
    return np.array(table)


def summarize(table, n):
    return {
        a: {
            "hits": int(h),
            "directional_n": int(d),
            "mae_pp": e / n,
            "large_misses": int(m),
        }
        for a, (h, d, e, m) in zip(ARMS, table.sum(axis=0), strict=True)
    }


def draws(groups):
    main = groups["joint"]
    rest = [main.index(k) for k in groups["other48"]]
    yield "main", np.array(list(combinations(range(len(main)), 4)))
    yield "outside", np.array(list(combinations(rest, 4)))
    bj = main.index("北京")
    yield "fixed", np.array([(bj, *r) for r in combinations(rest, 3)])


def rank(x, benchmark):
    return {
        "benchmark": int(benchmark),
        "median": float(np.median(x)),
        "at_least": int((x >= benchmark).sum()),
        "above": int((x > benchmark).sum()),
    }


def compare(tables, reference, choices):
    result: dict = {"n": len(choices)}
    both = {a: np.ones(len(choices), dtype=bool) for a in ARMS}
    strict = {a: ok.copy() for a, ok in both.items()}
    for stage, table in zip(STAGES, tables, strict=True):
        ref = table[reference].sum(axis=0)
        scores = {}
        hits = {}
        for i, a in enumerate(ARMS):
            h, d, e, _ = table[:, i, :].T
            hits[a] = h[choices].sum(axis=1)
            scores[a] = rank(hits[a], ref[i, 0])
            both[a] &= hits[a] >= ref[i, 0]
            strict[a] &= (
                both[a]
                & (d[choices].sum(axis=1) >= ref[i, 1])
                & (e[choices].sum(axis=1) <= ref[i, 2] + 1e-9)
            )
        for a, b in ("NM", "LN", "JL", "JM"):
            scores[a + "-" + b] = rank(
                hits[a] - hits[b], scores[a]["benchmark"] - scores[b]["benchmark"]
            )
        result[stage] = scores
    result["both"] = {a: int(v.sum()) for a, v in both.items()}
    result["both_with_mae_and_coverage"] = {a: int(v.sum()) for a, v in strict.items()}
    result["both_M_and_J"] = int((both["M"] & both["J"]).sum())
    return result


def evaluate(proxy, cal):
    groups = proxy["initial"]["groups"]
    main = groups["joint"]
    ref = [main.index(k) for k in groups["primary"]]
    if len(ref) != 4 or set(main) - set(groups["primary"]) != set(groups["other48"]):
        raise ValueError("unmatched panel")
    panels: dict = {}
    tables: dict = {"common": [], "early": [], "recent": []}
    for s, lag in zip(STAGES, (2, 1), strict=True):
        g = proxy[s]
        seq = g["windows"]
        if g["groups"] != groups or len(seq) != 175:
            raise ValueError("changed calendar or city set")
        if any(
            w["origin"] != u["origin"]
            for w, u in zip(seq, proxy["initial"]["windows"], strict=True)
        ):
            raise ValueError("mismatched stages")
        data = records(seq, cal, lag)
        full = combine(data, groups["primary"], 0, 175)
        panels[s] = {"full_primary": summarize(full, 700)}
        for period, lo, hi in (
            ("common", 0, 156),
            ("early", 0, 86),
            ("recent", 86, 156),
        ):
            summary = {}
            for key, names in groups.items():
                items = {k: data[k][-156:] for k in names}
                table = combine(items, names, lo, hi)
                if key == "joint":
                    tables[period].append(table)
                summary[key] = summarize(table, (hi - lo) * len(names))
            panels[s][period] = summary
        for a in "NLJ":
            for p, r in [
                ("all", panels[s]["full_primary"]),
                ("recent", panels[s]["recent"]["primary"]),
            ]:
                anchor = g["results"]["primary"][p]["scores"][a]
                if any(abs(r[a][k] - anchor[k]) > 1e-10 for k in anchor if k in r[a]):
                    raise ValueError("primary score mismatch")
    ranks: dict[str, dict] = {period: {} for period in tables}
    for pool, choices in draws(groups):
        for period, rows in tables.items():
            ranks[period][pool] = compare(rows, ref, choices)
    return {"panels": panels, "ranks": ranks}
