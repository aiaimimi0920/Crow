"""Published price diffusion via two consecutive transitions through flat prints."""

from collections import Counter
from datetime import date

from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_direction_metrics import hit, scores
from .city_resale_era import MAIN, PEERS
from .city_resale_flatfill import history
from .city_reversal_metrics import paired

ARMS = "PHDFSBG"


def flow(paths, pool, city, s):
    """Orient every peer relative to the existing call. Never vote for oneself."""
    counts = Counter(tuple(s * x for x in paths[k]) for k in pool if k != city)
    start = end = first = second = direct1 = direct2 = 0
    for (a, b, c), n in counts.items():
        start += n * a
        end += n * c
        first += n * ((a == 1 and b == 0) - (a == 0 and b == 1))
        second += n * ((b == 0 and c == -1) - (b == -1 and c == 0))
        direct1 += n * ((a == 1 and b == -1) - (a == -1 and b == 1))
        direct2 += n * ((b == 1 and c == -1) - (b == -1 and c == 1))
    return {
        "start": start,
        "end": end,
        "first": first,
        "second": second,
        "direct1": direct1,
        "direct2": direct2,
        "through": counts[1, 0, -1],
        "reverse": counts[-1, 0, 1],
    }


def relay(x):
    return x["start"] > 0 and x["end"] >= 0 and min(x["first"], x["second"]) > 0


def predict(paths, city, original, pools=(MAIN, PEERS)):
    s = direction(original)
    calls = dict.fromkeys("L" + ARMS, original)
    last = s * paths[city][-1]
    if not s or last > 0:
        return calls, None
    a, b = (flow(paths, pool, city, s) for pool in pools)
    x = {k: a[k] + b[k] for k in a}
    if x["start"] <= 0 or x["end"] < 0:
        return calls, None
    active = {
        "P": relay(x),
        "H": relay(x) and x["through"] > x["reverse"],
        "D": min(x["direct1"], x["direct2"]) > 0,
        "F": x["first"] > 0,
        "S": x["second"] > 0,
        "B": x["end"] < x["start"],
        "G": relay(a) and relay(b),
    }
    for arm, yes in active.items():
        if yes:
            calls[arm] = -original / 2
            if direction(calls[arm]) != -s:
                raise ValueError("lost directional coverage")
    return calls, {"main": a, "peers": b, "total": x, "local": last}


def replay(rows, cal, lag):
    seq = []
    for w in rows:
        days = history(cal, w, lag)
        paths = {
            k: tuple(direction(cal[d][1][k] - 1000) for d in days)
            for k in set(w["cities"]).union(MAIN, PEERS)
        }
        group = []
        for k, c in w["cities"].items():
            f, proof = predict(paths, k, c["forecast_pct"]["L"])
            group.append(
                {
                    "city": k,
                    "origin": w["origin"],
                    "issued_on": w["issued_on"],
                    "reference_month": w["reference_month"],
                    "forecast_pct": f,
                    "forecast_sign": {a: direction(x) for a, x in f.items()},
                    "evidence": proof,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
            )
        seq.append(group)
    return seq


def stress(changes):
    spaced = []
    after: dict[str, date] = {}
    excluded: Counter[date] = Counter()
    for c in changes:
        t = date.fromisoformat(c["origin"])
        city = c["city"]
        if city not in after or t >= after[city]:
            spaced.append(c)
            after[city] = add_months(t, 6)
        delta = int(hit(c, "P")) - int(hit(c, "L"))
        for i in range(1, 7):
            excluded[add_months(t, i)] += delta
    return {
        "spaced": paired(spaced, "P", "L"),
        "without_one": paired(changes, "P", "L")["net"] - max([0, *excluded.values()]),
        "without_bj": paired([c for c in changes if c["city"] != "北京"], "P", "L"),
        "local_flat": paired(
            [c for c in changes if not c["evidence"]["local"]], "P", "L"
        ),
        "local_opposite": paired(
            [c for c in changes if c["evidence"]["local"]], "P", "L"
        ),
        "through": paired(
            [c for c in changes if c["evidence"]["total"]["through"]], "P", "L"
        ),
        "separate": paired(
            [c for c in changes if not c["evidence"]["total"]["through"]], "P", "L"
        ),
    }


def summary(seq):
    cells = [c for group in seq for c in group]
    changes = [c for c in cells if c["forecast_sign"]["P"] != c["forecast_sign"]["L"]]
    stats = {k: scores(cells, k) for k in "L" + ARMS}
    if len({v["directional_n"] for v in stats.values()}) != 1:
        raise ValueError("different coverage")
    return {
        "n": len(cells),
        "scores": stats,
        "pairs": {a: paired(cells, a, "L") for a in ARMS},
        "moves": paired(changes, "P", "L"),
        "stress": stress(changes),
    }


def study(seq, prior):
    z = {"ledger": [c for group in seq for c in group if c["evidence"] is not None]}
    for tag, batch in (("all", seq), ("recent", seq[-70:])):
        if tag == "recent" and len(seq) < 70:
            continue
        stats = summary(batch)
        if stats["scores"]["L"] != prior[tag]["scores"]["L"]:
            raise ValueError("different baseline")
        z[tag] = stats
    return z


def passes(z, strict):
    x = z["all"]
    p = x["pairs"]["P"]
    ok = p["net"] > 0 and p["mae_delta_pp"] <= 0
    if strict:
        h = x["stress"]
        ok &= (
            min(h["spaced"]["net"], h["without_bj"]["net"], h["without_one"]) > 0
            and z["recent"]["pairs"]["P"]["net"] > 0
            and p["net"] > max(x["pairs"][k]["net"] for k in "BD")
        )
    return ok
