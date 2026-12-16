"""Directional switch rates in two at-risk populations at the same release."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_drift import moves
from .city_reversal_metrics import paired

ARMS = "NBDRLMAPF"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def states(book, keys, m, at):
    if add_months(m, -3) < min(book):
        return {}
    result = {}
    for k in keys:
        v = prices(book, m, k, 4, at)
        result[k] = moves(v[:3]), direction(v[-1] - 1000)
    return result


def support(voters, s):
    left = [b for a, b in voters if a == -s]
    right = [b for a, b in voters if a == s]
    u, v = len(left), len(right)
    i, j = left.count(s), right.count(-s)
    majority = sum(b * s for _, b in voters) > 0
    gain = i * v > j * u
    # Worst deletions: remove one entrant or one non-exit.
    robust = (
        u > 1 and v > 1 and gain and (i - 1) * v > j * (u - 1) and i * (v - 1) > j * u
    )
    return {
        "B": robust and majority,
        "R": robust,
        "M": majority,
        "A": majority and i > j,
        "L": gain and majority,
    }


def forecast(n, s, base, lag, local):
    flags = {**base, "D": True, "P": lag["B"], "F": local["B"]}
    p = dict.fromkeys(ARMS, n)
    if direction(n) == -s:
        for a, q in flags.items():
            if q:
                p[a] = -n / 2
    return p


def replay(windows, clock, book, ids, train):
    own, other = book
    keys = sorted(other[min(other)]["ticks"])
    if set(keys) & set(ids) or (set(keys) | set(ids)) & set(HOLDOUT_CITIES):
        raise ValueError("overlapping or reserved cities")
    rows = []
    for w in windows:
        info = clock[w["origin"]]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        here = states(own, ids, m, at)
        peers = states(other, keys, m, at)
        prev = states(other, keys, add_months(m, -1), at)
        cells = {}
        for k, c in w["cities"].items():
            old, s = here.get(k, (0, 0))
            n = c["forecast_pct"]["N"]
            p = dict.fromkeys(ARMS, n)
            data = {}
            if old * s < 0 and direction(n):
                base = support(peers.values(), s)
                lag = support(prev.values(), s)
                local = support([q for h, q in here.items() if ids[h] != ids[k]], s)
                p = forecast(n, s, base, lag, local)
                data = {"side": s, "confirmed": base["B"]}
            cells[k] = {**project(c, p), **data}
        rows.append({"origin": w["origin"], "cities": cells})
    for w in rows:
        info = clock[w["origin"]]
        end = add_months(date.fromisoformat(info["reference_month"] + "-01"), 3)
        for k, c in w["cities"].items():
            if "side" in c:
                c["early"] = (
                    moves(prices(own, end, k, 3, info["label_ready"])) == c["side"]
                )
    return rows


def detail(cs):
    def late(c):
        return c["observed_sign"] == c["side"]

    return {
        "n": len(cs),
        "early": sum(c["early"] for c in cs),
        "late": sum(late(c) for c in cs),
        "both": sum(c["early"] and late(c) for c in cs),
        "effect": paired(cs, "B", "N"),
    }


def audit(rows):
    by = defaultdict(list)
    matched = defaultdict(list)
    events = []
    for w in rows:
        bins = defaultdict(lambda: defaultdict(list))
        for k, c in w["cities"].items():
            if "side" not in c:
                continue
            s = c["side"]
            group = "taken" if s == c["forecast_sign"]["N"] else "ignored"
            by[group].append(c)
            if c["confirmed"]:
                by[group + "_backed"].append(c)
                bins[s][group].append(c)
                if group == "ignored":
                    events.append([w["origin"], k, s, c["observed_sign"]])
        for batch in bins.values():
            if len(batch) == 2:
                for group, cs in batch.items():
                    matched[group].extend(cs)
    return {
        "breaks": {k: detail(cs) for k, cs in by.items()},
        "matched": {k: detail(cs) for k, cs in matched.items()},
        "events": events,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in ARMS[3:]:
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    return {}
