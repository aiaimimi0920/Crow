"""Price recovery after simultaneous flat releases, not a transaction classifier."""

from collections import Counter, defaultdict
from datetime import date, timedelta
from math import fsum, prod

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_listgap import evaluate

ARMS = "PHABCDE"
FLAT = [1000] * 4


def confirmed(moves):
    city, *parts = moves
    return city if city and parts.count(city) >= 2 else 0


def fixed(now, then):
    return [int(x > y + 1) - int(x < y - 1) for x, y in zip(now, then, strict=True)]


def chained(path):
    def compare(xs):
        mid = 2000 ** len(xs)
        return int(prod(2 * x - 1 for x in xs) > mid) - int(
            prod(2 * x + 1 for x in xs) < mid
        )

    return [compare(column) for column in zip(*path, strict=True)]


def evidence(series):
    last = {}
    result = {}
    for i, (month, entry) in enumerate(series.items()):
        for k, r in entry["cities"].items():
            if r["resale"] == FLAT:
                last[k] = (i, month, r)
                continue
            if k not in last:
                continue
            start, f, first = last[k]
            if not 3 <= i - start <= 12:
                continue
            both = first["new"] == FLAT
            same = entry["base"] == series[f]["base"]
            levels = fixed(r["fixed"], first["fixed"]) if same else None
            path = [
                v["cities"][k]["resale"]
                for v in list(series.values())[start + 1 : i + 1]
            ]
            chain = chained(path)
            a = confirmed(levels) if same else 0
            p = a if both else 0
            c = confirmed(chain) if both else 0
            result[month, k] = {
                "flat": f,
                "age": i - start,
                "both": both,
                "fixed": levels,
                "chain": chain,
                "signals": {
                    "P": p,
                    "H": p,
                    "A": a,
                    "B": levels[0] if both and same else 0,
                    "C": c,
                    "D": p if p == c else 0,
                },
            }
    return result


def decide(tape, stage, series, features):
    results = []
    used = set()
    delayed_used = set()
    for t, issued, cells in tape:
        m = str(
            add_months(
                date.fromisoformat(t).replace(day=1), -2 if stage == "initial" else -1
            )
        )[:7]
        if m not in series:
            continue
        by = date.fromisoformat(series[m]["day"])
        if str(by) > issued:
            raise ValueError("unavailable price release")
        ready = str(by + timedelta(days=7)) <= issued
        for k, v in cells.items():
            if (m, k) not in features:
                continue
            row = features[m, k]
            x = v["joint"]
            moves = "".join(
                a for a, s in row["signals"].items() if s * direction(x) < 0
            )
            delayed = moves if ready else ""
            key = k, row["flat"]
            if "P" in moves and key not in used:
                moves += "E"
                used.add(key)
            if "P" in delayed and key not in delayed_used:
                delayed += "E"
                delayed_used.add(key)
            results.append(
                {
                    **row,
                    "base": x,
                    "city": k,
                    "month": m,
                    "origin": t,
                    "issued": issued,
                    "moves": moves,
                    "delayed": delayed,
                }
            )
    return results


def compare(rows, batch, ref):
    ts = [t for t, _, _ in batch]
    rows = [r for r in rows if r["origin"] >= ts[0]]
    pools = defaultdict(list)
    gains = Counter()
    for r in rows:
        d = direction(r["base"])
        if d and r["both"] and r["fixed"] is not None:
            pools[r["origin"], d].append(r)
        if "P" in r["moves"]:
            gains[r["flat"]] -= d * direction(r["target"])
    random = fsum(
        sum("P" in r["moves"] for r in pool)
        * sum(-d * direction(r["target"]) for r in pool)
        / len(pool)
        for (_, d), pool in pools.items()
    )
    n, base = ref["n"], ref["scores"]["joint"]
    arms = {a: evaluate(rows, a, ts, n, base) for a in ARMS}
    if gains.total() != arms["P"]["net"]:
        raise ValueError("event attribution failed")
    return {
        "n": n,
        "base": base,
        "arms": arms,
        "random_net": random,
        "eligible": sum(map(len, pools.values())),
        "by_flat": dict(gains),
        "drop_flat": gains.total() - max([0, *gains.values()]),
        "from_2021": sum(v for m, v in gains.items() if m.startswith("2021-")),
    }


def passes(q):
    z = q["all"]
    p = z["arms"]["P"]
    return (
        p["net"] > max(0, z["random_net"])
        and min(p["delayed_net"], p["drop_city"], p["drop_six"], z["drop_flat"]) > 0
        and p["mae"] <= min(z["base"]["mae"], z["arms"]["H"]["mae"])
        and q["recent"]["arms"]["P"]["net"] >= 0
    )
