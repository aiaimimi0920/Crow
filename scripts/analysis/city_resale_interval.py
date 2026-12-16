"""Unavailable-information decomposition only. Never feed these rows to an estimator."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_pmi_once import prices


def targets(ticks, seen):
    if len(ticks) != 6 or seen not in (1, 2):
        raise ValueError("unexpected horizon")

    def side(q):
        return direction(prod(q) - 1000 ** len(q))

    return side(ticks), side(ticks[:seen]), side(ticks[seen:])


def clock_check(stage, seq, i, cal):
    current = seq[stage][i]
    first = seq["revision"][i + 1]
    second = seq["initial"][i + 2]
    later = seq[stage][i + 3]
    t = date.fromisoformat(current["origin"]).replace(day=1)
    seen = 1 if stage == "initial" else 2
    release = cal[add_months(t, 1)]["public_by_day"]
    if not (
        first["reference_month"] == second["reference_month"] == str(t)[:7]
        and first["issued_on"] == cal[t]["public_by_day"]
        and current["issued_on"]
        < first["issued_on"]
        < second["issued_on"]
        < release
        <= later["issued_on"]
        and later["reference_month"] == str(add_months(t, seen))[:7]
        and cal[add_months(t, seen)]["public_by_day"]
        <= later["issued_on"]
        < cal[add_months(t, seen + 1)]["public_by_day"]
        and str(add_months(t, 6))[:7] == current["target_month"]
    ):
        raise ValueError("unmatched dates for the future-call diagnostic")
    return t, seen


def peer(cells, ids):
    counts = Counter()
    for k, s in cells.items():
        counts[ids[k]] += s
    total = sum(counts.values())
    return {k: direction(total - counts[ids[k]]) for k in cells}


def contrasts(stage, n, first, second, later, market, next_market, prefix):
    def adopt(v):
        return -n if v * n < 0 else n

    a, b, c = map(adopt, (first, second, later))
    gap = b if stage == "initial" else a
    vote = adopt(next_market)
    turn = next_market * market < 0 and vote != n
    local = gap != n
    return {
        "first": (n, a),
        "second": (n, b),
        "second_first": (a, b),
        "both": (n, a if a == b else n),
        "only_first": (n, a if b == n else n),
        "only_second": (n, b if a == n else n),
        "gap": (n, gap),
        "increment": (gap, c),
        "third": (n, c),
        "prefix": (n, adopt(prefix)),
        "aligned": (n, c if c == prefix else n),
        "unaligned": (n, c if c != prefix else n),
        "market": (n, vote),
        "market_turn": (n, vote if turn else n),
        "both_turn": (n, vote if turn and local else n),
        "local_only": (n, gap if not turn else n),
        "market_only": (n, vote if turn and not local else n),
    }


def summarize(rows):
    by = defaultdict(Counter)
    for y, pairs in rows:
        for name, (a, b) in pairs.items():
            by[name].update(
                n=1,
                changed=int(a != b),
                gained=int(a != y == b),
                lost=int(a == y != b),
                net=int(b == y) - int(a == y),
            )
    for total, left, right in [
        ("third", "gap", "increment"),
        ("third", "aligned", "unaligned"),
        ("first", "both", "only_first"),
        ("second", "both", "only_second"),
        ("market_turn", "both_turn", "market_only"),
        ("gap", "both_turn", "local_only"),
    ]:
        if by[total]["net"] != by[left]["net"] + by[right]["net"]:
            raise ValueError("unbalanced attribution")
    return dict(by)


def study(stage, seq, windows, cal, ids, expected):
    def sides(w):
        return {k: direction(v["forecast_pct"]["N"]) for k, v in w["cities"].items()}

    buckets = defaultdict(list)
    for i, w in enumerate(windows[stage][:-3]):
        t, seen = clock_check(stage, seq, i, cal)
        if w["origin"] != seq[stage][i]["origin"]:
            raise ValueError("unmatched start")
        now = sides(w)
        a = sides(windows["revision"][i + 1])
        b = sides(windows["initial"][i + 2])
        c = sides(windows[stage][i + 3])
        v = peer(now, ids)
        u = peer(b if stage == "initial" else a, ids)
        for k, n in now.items():
            ticks = prices(cal, add_months(t, 6), k, 6, seq[stage][i]["label_ready"])
            full, part, tail = targets(ticks, seen)
            if full != w["cities"][k]["observed_sign"]:
                raise ValueError("unmatched six-month sign")
            pairs = contrasts(stage, n, a[k], b[k], c[k], v[k], u[k], part)
            for name in ("joint", ids[k]):
                if name in expected:
                    buckets[name].append((full, tail, pairs))
    out = {}
    for name in expected:
        rows = buckets[name]
        full = summarize((y, p) for y, _, p in rows)
        tail = summarize((z, p) for _, z, p in rows)
        prior = expected[name]["all"]["audit"]["oracle_only"]["3"]
        if any(full["third"][k] != prior[k] for k in ("n", "net", "gained", "lost")):
            raise ValueError("third call does not reproduce prior audit")
        out[name] = {
            "full": full,
            "remaining": tail,
            "sign_changed": sum(y != z for y, z, _ in rows),
        }
    return out
