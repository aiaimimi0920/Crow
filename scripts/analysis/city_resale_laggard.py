"""Identify failing participation among three-month market leaders."""

from collections import defaultdict
from datetime import date
from math import prod

from .city_direction import direction
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_netflat import certain, poll
from .city_reversal_metrics import paired

ARMS = "NBDAPSLC"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def market(seqs):
    quarters = [direction(prod(seq) - 10**9) for seq in seqs]
    side = poll(quarters)
    last = [direction(seq[-1] - 1000) for seq in seqs]
    if side * sum(last) <= 0:
        return 0, False, False
    active = [v * side for q, v in zip(quarters, last, strict=True) if q == side]
    return (
        side,
        3 * sum(v <= 0 for v in active) >= len(active),
        3 * active.count(-1) >= len(active),
    )


def apply(n, ticks, signals):
    v, stall, strict = signals
    end = (ticks[-1] - 1000) * v <= 0
    q = certain(ticks) * v
    weak = q <= 0
    flags = {
        "B": stall and end and weak,
        "D": end and weak,
        "A": stall and end,
        "P": stall and weak,
        "S": stall,
        "L": strict and end and weak,
        "C": stall and end and (sum(ticks) - 3000) * v <= 0,
    }
    aligned = n * v > 0
    p = {a: -n / 2 if aligned and flags.get(a) else n for a in ARMS}
    return p, q, flags["B"] and v * n < 0


def replay(windows, clock, book, ids, train):
    own, peers = book
    out = []
    for w in windows:
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        signals = market([prices(peers, m, k, 3, at) for k in peers[m]["ticks"]])
        cells = {}
        for k, c in w["cities"].items():
            p, q, prior = apply(
                c["forecast_pct"]["N"], prices(own, m, k, 3, at), signals
            )
            cells[k] = {
                **project(c, p),
                "strength": q,
                "prior": prior,
                "month": info["reference_month"],
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    by = defaultdict(list)
    events = []
    expected = 0
    for w in rows:
        possible = defaultdict(list)
        count = defaultdict(int)
        for k, c in w["cities"].items():
            if "month" not in c:
                continue
            t = c["month"]
            base = c["forecast_sign"]["N"]
            possible[base].append(c["observed_sign"] * -base)
            if c["prior"]:
                by["already_opposed"].append(c)
            if c["forecast_sign"]["S"] != base:
                by["quarter_" + str(c["strength"])].append(c)
            if c["forecast_sign"]["B"] != base:
                count[base] += 1
                events.append([t, k, base, c["observed_sign"]])
                by[t[:4]].append(c)
                by["called_" + str(c["strength"])].append(c)
                if not ("2013-11" <= t <= "2014-04" or "2021-05" <= t <= "2021-07"):
                    by["outside"].append(c)
        expected += sum(
            n * sum(possible[s]) / len(possible[s]) for s, n in count.items()
        )

    def stats(cs):
        return {
            **paired(cs, "B", "N"),
            "base": sum(c["forecast_sign"]["N"] == c["observed_sign"] for c in cs),
        }

    return {
        "by": {k: stats(cs) for k, cs in by.items()},
        "events": events,
        "random_net": expected,
    }


def extra_checks(stats, transfer, checks):
    g = stats["joint"]["all"]
    for a in "APSLC":
        checks["beat_" + a] = g["pairs"]["B-" + a]["net"] > 0
    by = g["audit"]["by"]
    net = g["pairs"]["B-N"]["net"]
    checks["beat_random"] = net > g["audit"]["random_net"]
    checks["outside"] = by.get("outside", {}).get("net", 0) > 0
    checks["omit_year"] = net > max(
        (v["net"] for k, v in by.items() if k.isdigit()), default=0
    )
    return {}
