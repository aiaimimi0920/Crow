"""Estimate countertrend frequency before the six-month signal window."""

from collections import Counter, defaultdict
from math import comb, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def ranking(cal, w, m, members, peers, n):
    months = [add_months(m, i) for i in range(-5 - 3 * n, -5)]
    if not all(d in cal for d in months):
        return None
    if any(str(cal[d][0]) > w["issued_on"] for d in months):
        raise ValueError("unavailable market history")
    names = set(members) | set(peers)
    if any(not names <= cal[d][1].keys() for d in months):
        return None
    market = 0
    values = {k: [0, 0, 0, 0] for k in members}
    for i in range(0, len(months), 3):
        q = {k: prod(cal[d][1][k] for d in months[i : i + 3]) - 10**9 for k in names}
        count = Counter(direction(q[k]) for k in peers)
        s = next((x for x in (-1, 1) if 2 * count[x] > len(peers)), 0)
        market += int(s != 0)
        for k, r in values.items():
            if q[k] * s < 0:
                r[0] += 1
                r[1 if s > 0 else 2] += 1
            r[3] += abs(q[k])
    if market * 2 < n:
        return None
    return {
        "start": str(months[0])[:7],
        "end": str(months[-1])[:7],
        "market": market,
        "values": values,
    }


def qualify(ranks, k, h):
    values = ranks["values"]
    record = values[k]
    columns = (0, 1 if h > 0 else 2, 3)
    worst = [sum(v[j] >= record[j] for v in values.values()) for j in columns]
    flags = "".join(
        a for a, r in zip("PBC", worst, strict=True) if 4 * r <= len(values)
    )
    return {
        "actions": flags + "D",
        "ranks": worst,
        "counts": record,
        **{j: ranks[j] for j in ("start", "end", "market")},
    }


def replay(g, cal, stage, parent, n):
    tape = []
    for w in g["windows"]:
        m = history(cal, w, 2 if stage == "initial" else 1)[-1]
        rows = {}
        cache = {}
        for k, r in parent.get(w["origin"], {}).items():
            if "P" not in r["actions"]:
                continue
            group, other = (
                ("joint", "market16")
                if k in g["groups"]["joint"]
                else ("market16", "other48")
            )
            if group not in cache:
                cache[group] = ranking(
                    cal, w, m, g["groups"][group], g["groups"][other], n
                )
            if cache[group]:
                rows[k] = qualify(cache[group], k, w["cities"][k]["forecast_sign"]["A"])
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
    return tape


def random_subset(batches):
    distribution = {0: 1}
    choices = 0
    for wins, losses, take in batches:
        choices += int(0 < take < wins + losses)
        next_counts = Counter()
        for hits in range(max(0, take - losses), min(wins, take) + 1):
            ways = comb(wins, hits) * comb(losses, take - hits)
            for net, count in distribution.items():
                next_counts[net + 2 * hits - take] += count * ways
        distribution = next_counts
    return {
        "alternatives": choices,
        "distribution": sorted([v, n] for v, n in distribution.items()),
    }


def selection(ledger, months):
    buckets = defaultdict(list)
    for r in ledger:
        if r["net"] not in (-1, 1) or "D" not in r["actions"]:
            raise ValueError("expected binary opportunity")
        buckets[r["origin"], r["h"]].append(r)
    result = {}
    for arm in "PBCD":
        batches = []
        for rows in buckets.values():
            wins = sum(r["net"] == 1 for r in rows)
            take = sum(arm in r["actions"] for r in rows)
            batches.append((wins, len(rows) - wins, take))
        chosen = [r for r in ledger if arm in r["actions"]]
        dropped = [r for r in ledger if arm not in r["actions"]]
        net = sum(r["net"] for r in chosen)
        by_date = Counter()
        for r in chosen:
            by_date[r["origin"]] += r["net"]
        values = [by_date[t] for t in months]
        result[arm] = {
            "unselected": [len(dropped), sum(r["net"] for r in dropped)],
            "outside_bj": sum(r["net"] for r in chosen if r["city"] != "北京"),
            "drop_six": net
            - max(sum(values[j : j + 6]) for j in range(len(values) - 5)),
            **random_subset(batches),
        }
    return result
