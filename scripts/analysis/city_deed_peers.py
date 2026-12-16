"""Cross-fitted forecast majorities and exact conditional selection counts."""

from __future__ import annotations

from collections import Counter, defaultdict
from math import comb

from .city_direction import direction


def predict(n: float, major: int, vote: int, first: bool, ready: bool) -> dict:
    opposed = ready and direction(n) * major < 0
    agree = vote == major and opposed
    flags = {
        "B": first and agree,
        "R": agree,
        "D": first and opposed and bool(vote),
        "X": first and opposed and vote == -major,
        "A": opposed,
        "M": first and opposed and not vote,
    }
    p = {a: -n / 2 if ok else n for a, ok in flags.items()}
    return {**p, "N": n, "H": n / 2 if flags["B"] else n}


def apply(w: dict, groups: dict, clock: dict, seen: set) -> tuple[dict, dict | None]:
    t = w["origin"]
    info = clock[t]["signal"]
    ready = bool(info and info["current"] and info["previous"])
    vote = info["votes"]["D"] if ready else 0
    first = ready and info["month"] not in seen
    if first:
        seen.add(info["month"])
    cells = w["cities"]
    if cells.keys() != groups.keys() or len(set(groups.values())) < 2:
        raise ValueError("unmatched groups")
    total = Counter()
    for k, c in cells.items():
        total[groups[k]] += direction(c["forecast_pct"]["N"])
    overall = sum(total.values())
    signs = {g: direction(overall - q) for g, q in total.items()}
    batch = {}
    for k, c in cells.items():
        p = predict(c["forecast_pct"]["N"], signs[groups[k]], vote, first, ready)
        p["U"] = c["forecast_pct"]["U"]
        batch[k] = {
            "forecast_pct": p,
            "forecast_sign": {a: direction(q) for a, q in p.items()},
            "observed_pct": c["observed_pct"],
            "observed_sign": c["observed_sign"],
        }
    row = {"origin": t, "cities": batch}
    if not first:
        return row, None
    event = {
        "origin": t,
        "month": info["month"],
        "vote": vote,
        "balance": overall,
        "truth": sum(c["observed_sign"] for c in batch.values()),
        "outside": signs,
        "eligible": overall * vote > 0,
        "strong": abs(overall) * 2 > len(cells),
        "effects": {},
    }
    for a in "ABDXM":
        effects = []
        for c in batch.values():
            f = c["forecast_sign"]
            if f["N"] != f[a]:
                y = c["observed_sign"]
                effects.append(int(y == f[a]) - int(y == f["N"]))
        event["effects"][a] = {"n": len(effects), "net": sum(effects)}
    return row, event


def selections(points: list[int], count: int) -> Counter:
    if not 0 <= count <= len(points):
        raise ValueError("invalid subset size")
    ways = [Counter({0: 1})] + [Counter() for _ in range(count)]
    for i, x in enumerate(points):
        for j in range(min(count, i + 1), 0, -1):
            for score, n in ways[j - 1].items():
                ways[j][score + x] += n
    result = ways[count]
    if sum(result.values()) != comb(len(points), count):
        raise ValueError("lost subset multiplicity")
    return result


def randomization(events: list) -> dict:
    observed = sum(e["effects"]["A"]["net"] for e in events if e["eligible"])
    actual = sum(e["effects"]["B"]["net"] for e in events)
    summary = {
        "global_net": observed,
        "actual_net": actual,
        "selected": sum(e["eligible"] for e in events),
    }
    for mode, key in (
        ("year", lambda e: e["origin"][:4]),
        ("month", lambda e: e["origin"][5:7]),
        ("market", lambda e: (direction(e["balance"]), e["strong"])),
    ):
        buckets = defaultdict(list)
        for e in events:
            buckets[key(e)].append(e)
        dist = Counter({0: 1})
        for bucket in buckets.values():
            counts = selections(
                [e["effects"]["A"]["net"] for e in bucket],
                sum(e["eligible"] for e in bucket),
            )
            new = Counter()
            for a, x in counts.items():
                for b, y in dist.items():
                    new[a + b] += x * y
            dist = new
        summary[mode] = {
            "total": sum(dist.values()),
            "at_least": sum(n for v, n in dist.items() if v >= observed),
            "min": min(dist),
            "max": max(dist),
        }
    return summary
