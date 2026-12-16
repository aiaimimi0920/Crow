"""Separate early alerts for a future model switch from realized price reversals."""

from collections import defaultdict
from datetime import date
from statistics import median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_resale_carryimpulse import impulse
from .city_resale_vetoshare import gain, spread

PAIRS = ("J-N", "B-N", "B-J", "C-J", "F-J", "M-J", "L-J")


def flow(records, w):
    votes, pair = impulse(records, w)
    if not votes or pair[1] != w["reference_month"]:
        return 0
    return votes[0] if votes[0] == votes[1] == votes[2] else 0


def decide(f, old, market, now, last):
    j, n = f["J"], f["N"]
    sign = direction(j)
    calls = {"J": j, "N": n, **dict.fromkeys("BCFML", j)}
    if (
        not old
        or not sign
        or any(direction(v) != sign for v in (n, old["N"], old["J"]))
    ):
        return calls, False
    local = direction(2 * n - old["N"]) == -sign
    news = now == -sign
    rules = {
        "B": local and news,
        "C": local,
        "F": news,
        "M": direction(n + market) == -sign and news,
        "L": local and last == -sign,
    }
    calls.update({k: -j / 2 for k, yes in rules.items() if yes})
    return calls, True


def replay(rows, groups, train, records):
    result = []
    prev = {}
    last = 0
    for w in rows:
        day = w["issued_on"]
        if groups.keys() != w["cities"].keys():
            raise ValueError("different donor panel")
        if result:
            old = result[-1]
            if (
                old["issued_on"] >= day
                or add_months(date.fromisoformat(old["origin"]), 1).isoformat()
                != w["origin"]
            ):
                raise ValueError("nonconsecutive forecast")
        values = {k: c["forecast_pct"] for k, c in w["cities"].items()}
        now = flow(records, w)
        deltas = {k: values[k]["N"] - v["N"] for k, v in prev.items()}
        market = (
            {
                g: median(
                    v
                    for k, v in deltas.items()
                    if groups[k] != g and groups[k] in train
                )
                for g in set(groups.values())
            }
            if prev
            else {}
        )
        cells = {}
        for k, c in w["cities"].items():
            f, eligible = decide(
                values[k], prev.get(k), market.get(groups[k], 0), now, last
            )
            cells[k] = {**project(c, f), "eligible": eligible}
        result.append({**w, "cities": cells})
        prev = values
        last = now
    return result


def selection(rows):
    total = chosen = whole = net = 0
    expected = 0.0
    for w in rows:
        for sign in (-1, 1):
            pool = [
                c
                for c in w["cities"].values()
                if c["forecast_sign"]["J"] == sign and c["forecast_sign"]["C"] == -sign
            ]
            n = sum(c["forecast_sign"]["B"] == -sign for c in pool)
            total += len(pool)
            if n:
                chosen += n
                whole += n if n == len(pool) else 0
                expected += n * sum(gain(c, "C", "J") for c in pool) / len(pool)
                net += sum(gain(c, "B", "J") for c in pool)
    return {
        "pool": total,
        "chosen": chosen,
        "whole": whole,
        "expected": expected,
        "net": net,
    }


def audit(rows):
    # This separate pass never supplies a value to replay().
    events = defaultdict(list)
    for i, w in enumerate(rows):
        later = rows[i + 1]["cities"] if i + 1 < len(rows) else None
        for k, c in w["cities"].items():
            f = c["forecast_sign"]
            for a, b in (("B", "J"), ("B", "N")):
                if f[a] != f[b]:
                    events[a + "-" + b].append((i, k, gain(c, a, b)))
            if not c["eligible"]:
                continue
            if later is None:
                status = "missing"
            else:
                status = "turn" if later[k]["forecast_sign"]["N"] == -f["J"] else "stay"
            y = c["observed_sign"]
            v = int(y == -f["J"]) - int(y == f["J"])
            for arm in ("pool", "B", "C"):
                if arm == "pool" or f[arm] != f["J"]:
                    events[arm + "_" + status].append((i, k, v))
    return {
        "steps": {k: spread(v) for k, v in events.items()},
        "selection": selection(rows),
    }
