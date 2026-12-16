"""Within-city isolated moves, with only fully observable three-month follow-ups in training."""

from collections import Counter
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_flatfill import history
from .city_resale_yearmean import update


def leader(ticks, side):
    if not side or None in ticks:
        return None
    ids = [i for i, t in enumerate(ticks) if (t - 1000) * side > 0]
    return ids[0] if len(ids) == 1 else None


def outcome(rows, b, side):
    if len(rows) != 3 or any(None in r for r in rows):
        return None
    moves = [side * (prod(col) - 10**9) for col in zip(*rows, strict=True)]
    return all(v > 0 for i, v in enumerate(moves) if i != b), moves[b] < 0


def training(rows):
    if len(rows) != 27:
        raise ValueError("need a 27 month window")
    counts = [[[0, 0, 0] for _ in range(2)] for _ in range(3)]
    for i in range(24):
        for d, side in enumerate((-1, 1)):
            b = leader(rows[i], side)
            if b is not None:
                result = outcome(rows[i + 1 : i + 4], b, side)
                if result is not None:
                    slot = counts[b][d]
                    slot[0] += 1
                    slot[1] += int(result[0])
                    slot[2] += int(result[1])
    return counts


def accepted(slots):
    n, f, r = map(sum, zip(*slots, strict=True))
    return n >= 2 and 2 * f > n and f > r


def flags(b, side, counts):
    own = counts[b]
    other = [u for i, v in enumerate(counts) if i != b for u in v]
    direct = [own[int(side > 0)]]
    yes = (
        accepted(own),
        True,
        accepted(other),
        accepted(own + other),
        accepted(direct),
    )
    return "".join(a for a, ok in zip("PABCD", yes, strict=True) if ok)


def replay(g, cal, lag, bands, cache):
    out = []
    for i, w in enumerate(g["windows"]):
        m = history(cal, w, lag)[-1]
        dates = [add_months(m, j) for j in range(-26, 1)]
        ready = i >= 19 and all(d in bands for d in dates)
        if ready and max(str(cal[d][0]) for d in dates) > w["issued_on"]:
            raise ValueError("unpublished band input")
        cells = {}
        for k, c in w["cities"].items():
            side = -c["forecast_sign"]["J"]
            b = leader(bands[m][k], side) if ready else None
            event = None
            actions = ""
            if b is not None:
                if (m, k) not in cache:
                    cache[m, k] = training([bands[d][k] for d in dates])
                counts = cache[m, k]
                actions = flags(b, side, counts)
                event = {"index": b, "history": counts}
            cells[k] = {**update(c, actions), "event": event}
        out.append({**w, "plans": {"ready": ready}, "cities": cells})
    return out


def follow(seq, keys, bands):
    # This diagnostic is deliberately separate from replay.
    out: dict[str, Counter] = {a: Counter() for a in "PA"}
    for w in seq:
        m = date.fromisoformat(w["reference_month"] + "-01")
        for k in keys:
            c = w["cities"][k]
            if c["event"] is None:
                continue
            rows = [bands[add_months(m, i)][k] for i in (1, 2, 3)]
            result = outcome(rows, c["event"]["index"], -c["forecast_sign"]["J"])
            for a, h in out.items():
                if a not in c["flags"]:
                    continue
                if result is None:
                    h["missing"] += 1
                else:
                    f, r = result
                    h["n"] += 1
                    h["follow"] += int(f)
                    h["retreat"] += int(r)
                    h["both"] += int(f and r)
                    h["net_follow" if f else "net_rest"] -= (
                        c["forecast_sign"]["J"] * c["observed_sign"]
                    )
    return out


def shared(results):
    sets = []
    for g in results.values():
        hits = {}
        for name, keys in g["groups"].items():
            for a in "PA":
                hits[name, a] = {
                    (w["reference_month"], k, -c["forecast_sign"]["J"])
                    for w in g["windows"]
                    for k, c in w["cities"].items()
                    if k in keys and a in c["flags"]
                }
        sets.append(hits)
    x, y = sets
    return {
        k: {a: len(x[k, a] & y[k, a]) for a in "PA"}
        for k in results["initial"]["groups"]
    }


def stronger(z, d):
    scores = z["all"]["scores"]
    p, a = d["P"], d["A"]
    return p["follow"] * a["n"] > a["follow"] * p["n"] and all(
        scores["P"]["hits"] > scores[b]["hits"] for b in "ABC"
    )
