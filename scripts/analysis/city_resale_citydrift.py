"""Six disjoint, fully settled city errors; common market miss removed at each date."""

from collections import Counter, defaultdict
from datetime import date
from math import prod
from statistics import mean, median

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_resale_flatfill import history
from .city_resale_origintrace import apply
from .city_resale_votetwin import CLOCK


def settle(origin, predictions, donors, cal, m, at):
    months = [add_months(origin, j) for j in range(1, 7)]
    if months[-1] >= m or any(cal[d][0] >= at for d in months):
        raise ValueError("unsettled history")
    errors = {
        k: (prod(cal[d][1][k] for d in months) - 10**18) / 10**16 - f
        for k, f in predictions.items()
    }
    common = median(errors[k] for k in donors)
    return {k: (v, v - common) for k, v in errors.items()}


def decide(f, blocks):
    if len(blocks) != 6:
        raise ValueError("need six completed blocks")
    h = direction(f)
    raw, relative = zip(*blocks, strict=True)

    def votes(series):
        return [i for i, v in enumerate(series) if h * direction(f + v) < 0]

    r = votes(relative)
    u = votes(raw)
    d = votes(-v for v in relative)

    def stable(ids):
        return len(ids) >= 4 and ids[:2] == [0, 1]

    flags = stable(r), len(r) >= 4, stable(u), stable(d)
    return {
        "actions": "".join(a for a, yes in zip("PBCD", flags, strict=True) if yes),
        "votes": [r, u, d],
        "offset": median(relative),
    }


def replay(g, cal, lag):
    donors = sorted(set(g["groups"]["donors"]) - {"兰州"})
    keys = set(g["groups"]["joint"] + g["groups"]["market16"])
    eligible = sorted(keys.difference(donors))
    if (
        len(donors) != 35
        or len(eligible) != 33
        or not set(g["groups"]["primary"]) <= set(eligible)
    ):
        raise ValueError("incorrect partition")
    tape, archive, cache = [], {}, {}
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        at = date.fromisoformat(w["issued_on"])
        t = date.fromisoformat(w["origin"]).replace(day=1)
        if t >= date(2013, 5, 1):
            if w["cities"].keys() != keys or t in archive:
                raise ValueError("incomplete or duplicate panel")
            archive[t] = {k: c["forecast_pct"]["A"] for k, c in w["cities"].items()}
        origins = [add_months(m, -j) for j in range(7, 38, 6)]
        rows = {}
        if origins[-1] >= date(2013, 5, 1):
            for o in origins:
                if o not in cache:
                    cache[o] = settle(o, archive[o], donors, cal, m, at)
            rows = {
                k: decide(archive[t][k], [cache[o][k] for o in origins])
                for k in eligible
            }
        tape.append(
            {
                **{x: w[x] for x in CLOCK},
                "cities": {k: apply(c, rows.get(k)) for k, c in w["cities"].items()},
                "rows": rows,
                "blocks": [str(o) for o in origins] if rows else [],
            }
        )
    return tape, donors, eligible


def diagnostics(seq, keys, donors, prior):
    """Only here do we settle the current cross-section for the offset diagnostic."""
    flow = {a: Counter(n=0, saved=0, lost=0, net=0, overlap=0) for a in "PBCD"}
    loss = [[], [], [], []]
    phases = defaultdict(list)
    cities = defaultdict(list)
    for w in seq:
        cells = w["cities"]
        t = w["origin"]

        errors = {
            k: c["observed_pct"] - c["forecast_pct"]["A"] for k, c in cells.items()
        }
        center = median(errors[k] for k in donors)
        for k in keys:
            info = w["rows"][k]
            y = errors[k] - center
            d = info["offset"]
            for bucket, v in zip(loss, (0, d, d / 2, -d / 2), strict=True):
                bucket.append(abs(y - v))
            improvement = abs(y) - abs(y - d / 2)
            phases[int(t[5:7]) % 6].append(improvement)
            cities[k].append(improvement)
            gain = -cells[k]["observed_sign"] * cells[k]["forecast_sign"]["A"]
            overlap = "P" in prior.get(t, {}).get(k, {}).get("actions", "")
            for a in info["actions"]:
                flow[a].update(
                    n=1,
                    saved=int(gain > 0),
                    lost=int(gain < 0),
                    net=gain,
                    overlap=int(overlap),
                )
    per_city = {k: mean(v) for k, v in cities.items()}
    leave = [mean(v for k, v in per_city.items() if k != excluded) for excluded in keys]
    phase = [mean(phases[i]) for i in range(6)]
    return {
        "flow": flow,
        "n": len(loss[0]),
        "mae": list(map(mean, loss)),
        "phase": phase,
        "drop": [min(leave), max(leave)],
    }
