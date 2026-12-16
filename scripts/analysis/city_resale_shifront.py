"""Pre-issue rolling extremes and separate hindsight-only monotone ceilings."""

from collections import Counter
from math import fsum

from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def warning(pair, past, h):
    if h not in (-1, 1) or len(pair) != 2:
        raise ValueError("unexpected rate direction or tenor count")
    x, y = (h * d for d in pair)
    if min(x, y) <= 2:
        return None
    peak = None
    flags = ""
    if len(past) == 12:
        peak = [max(h * d for d in v) for v in zip(*past, strict=True)]
        a, b = x > peak[0], y > peak[1]
        flags = (
            ("P" if a and b else "")
            + ("B" if a else "")
            + ("C" if b else "")
            + ("D" if a or b else "")
        )
    return {"actions": flags, "strength": [x, y], "peak": peak}


def replay(g, source):
    tape = []
    past = []
    for w in g["windows"]:
        t = w["origin"]
        q = source["calendar"][t]
        if q["span"][-1] >= w["issued_on"]:
            raise ValueError("rate not available")
        pair = q["twice"][1:]
        rows = {}
        for k, old in source["rows"].get(t, {}).items():
            if not old["strong"]:
                continue
            h = w["cities"][k]["forecast_sign"]["A"]
            move = warning(pair, past[-12:], h)
            if bool(move) != ("P" in old["actions"]):
                raise ValueError("candidate signal drift")
            if move:
                rows[k] = move
        tape.append(
            {
                **{k: w[k] for k in CLOCK},
                "rows": rows,
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
            }
        )
        past.append(pair)
    return tape


def ceiling(rows):
    wins = [r["strength"] for r in rows if r["net"] == 1]
    losses = [r["strength"] for r in rows if r["net"] == -1]
    edges = [
        [j for j, (u, v) in enumerate(losses) if u >= x and v >= y] for x, y in wins
    ]
    owner = {}

    def augment(i, seen):
        for j in edges[i]:
            if j in seen:
                continue
            seen.add(j)
            if j not in owner or augment(owner[j], seen):
                owner[j] = i
                return True
        return False

    for i in range(len(edges)):
        augment(i, set())
    return len(wins) - len(owner)


def bounds(rows):
    months = Counter()
    for r in rows:
        months[r["origin"], r["h"]] += r["net"]
    return {
        "n": len(rows),
        "rescues": sum(r["net"] == 1 for r in rows),
        "monotone": ceiling(rows),
        "split": sum(ceiling([r for r in rows if r["h"] == h]) for h in (-1, 1)),
        "month_sign": sum(max(0, x) for x in months.values()),
    }


def outside(row):
    t = row["origin"][:7]
    return not ("2014-07" <= t <= "2015-10" or "2016-09" <= t <= "2017-08")


def summarize(z):
    for group, signal in z["signal"].items():
        rows = z["audit"][group]["ledger"]
        other = [r for r in rows if outside(r)]
        signal["hindsight_only"] = {"all": bounds(rows), "outside": bounds(other)}
        used = [r for r in other if "P" in r["actions"]]
        signal["drop_discovery"] = {
            "n": len(used),
            "net": sum(r["net"] for r in used),
            "delta": fsum(r["delta"] for r in used),
        }
