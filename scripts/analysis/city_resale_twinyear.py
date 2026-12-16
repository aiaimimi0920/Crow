"""Distinguish disjoint years of falling prices from overlapping annual windows."""

from collections import defaultdict
from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_resale_ceiling import band
from .city_reversal_metrics import paired

ARMS = "NBDACYPHR"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


def declines(cal, m, at):
    row = cal[m]
    if row["public_by_day"] > at:
        raise ValueError("unpublished annual prices")
    return {k for k, ticks in row["ticks"].items() if ticks[1] < 1000}


def annual(cal, m, at):
    prev = add_months(m, -12)
    if prev < min(cal):
        return None
    now = declines(cal, m, at)
    old = declines(cal, prev, at)
    compounded = set()
    if add_months(m, -23) >= min(cal):
        for k in cal[m]["ticks"]:
            seq = prices(cal, m, k, 24, at)
            if max(prod(seq[:12]), prod(seq[12:])) < 1000**12:
                compounded.add(k)
    return now, old, compounded


def decisions(own, env, k, half, local_chain):
    now, old, chain = env
    current, prior, _ = own
    both = len(now & old)
    weak = k in current
    return {
        "B": both > half and weak,
        "A": both > half,
        "C": both > half and weak and k in prior,
        "Y": len(now) > half and weak,
        "P": min(len(now), len(old)) > half and weak,
        "H": both > half + 1 and weak,
        "R": len(chain) > half and local_chain,
    }


def replay(windows, clock, book, ids, train):
    data, (pair, peers) = book
    cal = pair[0]
    keys = peers[min(peers)]["ticks"].keys()
    if keys & ids.keys() or cal.keys() != peers.keys():
        raise ValueError("unmatched or overlapping peer market")
    rows = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        own = annual(cal, m, at)
        env = annual(peers, m, at)
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            if c["forecast_sign"]["B"] > 0 and env:
                chain = bool(env[2]) and prod(prices(cal, m, k, 12, at)) < 1000**12
                action = decisions(own, env, k, len(keys) // 2, chain)
                p.update({a: -d / 2 for a, flag in action.items() if flag})
            cells[k] = {**project(c, p), "year_end": str(m)[:7]}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    last = {}
    for i, w in enumerate(rows):
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        for name in (
            *trend.periods(t),
            "year_" + t[:4],
            "phase_" + str((int(t[5:7]) - 1) % 6),
        ):
            by[name].extend(cs.values())
        if t >= "2022-01":
            by["post"].extend(cs.values())
        for k, c in cs.items():
            by[band(c)].append(c)
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                events.append([t, c["year_end"], k, c["observed_sign"]])
                if k not in last or i - last[k] >= 6:
                    last[k] = i
                    by["spaced"].append(c)
    years = [
        paired(cs, "B", "D")["net"]
        for name, cs in by.items()
        if name.startswith("year_")
    ]
    return {
        "events": events,
        "without_two": sum(sorted(years)[:-2]),
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    trend.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        audit = g["all"]["audit"]
        checks[name + "_recent_vs_D"] = g["recent"]["pairs"]["B-D"]["net"] > 0
        checks[name + "_without_two"] = audit["without_two"] > 0
        by = audit["slices"]
        for tag in ("post", "spaced"):
            checks[name + "_" + tag] = (
                tag in by and by[tag]["B"]["net"] > by[tag]["D"]["net"]
            )
        checks[name + "_phases"] = all(
            by[f"phase_{j}"]["B"]["net"] >= by[f"phase_{j}"]["D"]["net"]
            for j in range(6)
        )
        checks[name + "_2015"] = (
            by["year_2015"]["B"]["net"] >= by["year_2015"]["D"]["net"]
        )
    return {}
