"""Judge weak city calls using a different panel's simultaneous forecasts."""

from collections import Counter

import numpy as np

from .city_direction import direction
from .city_direction_metrics import hit
from .city_fold_harness import project
from .city_paired_study import summarize
from .city_resale_twinrank import rank

# G is the protocol's unanimous control; project() reserves U for coverage.
ARMS = "BGMWHP"
PAIRS = tuple(k + "-N" for k in ARMS) + tuple("B-" + k for k in ARMS[1:])


def poll(votes, strength):
    if len(votes) != 20 or len(strength) != 20:
        raise ValueError("need twenty peer cities")
    signs = np.sign(votes)
    big = signs[(strength >= 0.5) & (signs != 0)]
    small = signs[(strength < 0.5) & (signs != 0)]
    large = int(big[0]) if len(big) > 10 and np.all(big == big[0]) else 0
    return {
        "strong_n": len(big),
        "weak_n": len(small),
        "large": large,
        "agree": large if large * small.sum() > 0 else 0,
        "majority": int(np.count_nonzero(signs == 1) > 10)
        - int(np.count_nonzero(signs == -1) > 10),
        "unanimous": int(signs.sum() / 20),
    }


def freeze(calls, ticks, public, windows, lag):
    out = {}
    for i, w in enumerate(windows):
        if i < 12:
            continue
        m = i + 4 - lag
        if not public[m] <= w["issued_on"] < public[m + 1]:
            raise ValueError("different monthly release")
        strength = np.abs(rank(calls[i - 12 : i + 1]))
        out[w["origin"]] = {
            "poll": poll(calls[i, :20], strength[:20]),
            "strength": strength[20:].tolist(),
            "price": np.sign(ticks[m, 20:] - 1000).tolist(),
        }
    return out


def decide(n, record, j):
    f = dict.fromkeys("N" + ARMS, n)
    sign = direction(n)
    if not record or not sign:
        return f
    p = record["poll"]
    weak = record["strength"][j] < 0.5
    if p["agree"] == -sign:
        f["H"] = -n / 2
        if weak:
            f["B"] = -n / 2
            if record["price"][j] == -sign:
                f["P"] = -n / 2
    if weak:
        for arm, key in (("G", "unanimous"), ("M", "majority"), ("W", "large")):
            if p[key] == -sign:
                f[arm] = -n / 2
    return f


def evaluate(windows, archive, cities):
    rows = []
    index = {k: i for i, k in enumerate(cities)}
    bands = {k: Counter(n=0, hits=0) for k in ("same", "opposite", "no_majority")}
    events = []
    previous = {}
    spaced = Counter(n=0, net=0)
    for i, w in enumerate(windows):
        day = w["origin"]
        record = archive.get(day)
        cells = {}
        for city, c in w["cities"].items():
            j = index[city]
            n = c["forecast_pct"]["N"]
            f = decide(n, record, j)
            cell = cells[city] = project(c, f)
            if record and direction(n) and record["strength"][j] < 0.5:
                agree = record["poll"]["majority"] * direction(n)
                bands[{0: "no_majority", 1: "same", -1: "opposite"}[agree]].update(
                    n=1, hits=int(hit(cell, "N"))
                )
            if f["B"] != n:
                gain = int(hit(cell, "B")) - int(hit(cell, "N"))
                events.append([day, city, direction(n), gain])
                if i - previous.get(city, -6) >= 6:
                    previous[city] = i
                    spaced.update(n=1, net=gain)
        rows.append({"origin": day, "cities": cells})
    out = {"events": events, "spaced": spaced, "bands": bands}
    checks = {"spaced": spaced["net"] > 0}
    for key, seq in (("all", rows), ("recent", rows[-70:])):
        g = out[key] = summarize(seq, PAIRS)
        diff = g["pairs"]["B-N"]
        checks[key] = (
            diff["net"] > 0
            and diff["mae_delta_pp"] <= 0
            and g["scores"]["N"]["coverage"] == g["scores"]["B"]["coverage"]
        )
    g = out["all"]
    if sum(v[-1] for v in events) != g["pairs"]["B-N"]["net"]:
        raise ValueError("missing actions")
    out["month_side"] = len({(t, sign) for t, _, sign, _ in events})
    checks["year"] = min(v["B-N"] for v in g["omit_year"].values()) > 0
    checks["controls"] = all(g["pairs"]["B-" + k]["net"] > 0 for k in ARMS[1:])
    checks["intervals"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return {**out, "checks": checks}
