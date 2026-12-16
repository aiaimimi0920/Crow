"""Cross-panel agreement and exact allocation sensitivity for two-year declines."""

from collections import defaultdict
from datetime import date
from fractions import Fraction
from functools import lru_cache
from math import comb

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as prior
from .city_fold_harness import project
from .city_resale_ceiling import band
from .city_reversal_metrics import paired

ARMS = "NBDAIFHGM"
PAIRS = tuple(a + "-N" for a in ARMS[1:]) + tuple("B-" + a for a in ARMS[2:])


@lru_cache(maxsize=256)
def support(size, other, votes):
    total = size + other
    if min(size, other) <= 0 or not 0 <= votes <= total:
        raise ValueError("invalid ballot")
    low = max(size // 2 + 1, votes - other)
    high = min(size, votes - other // 2 - 1)
    ways = sum(
        comb(votes, i) * comb(total - votes, size - i) for i in range(low, high + 1)
    )
    return Fraction(ways, comb(total, size))


def decide(group, peers, own_yes, out_yes):
    p = support(group, peers, own_yes + out_yes)
    inside = own_yes > group // 2
    outside = out_yes > peers // 2
    return {
        "B": inside and outside,
        "A": outside,
        "I": inside,
        "F": own_yes + out_yes > (group + peers) // 2,
        "H": own_yes - 1 > group // 2 and out_yes - 1 > peers // 2,
        "G": 20 * p >= 19,
        "M": 2 * p > 1,
    }, p


def ballot(cal, m, at):
    obs = prior.annual(cal, m, at)
    return obs[0] & obs[1] if obs else set()


def replay(windows, clock, book, ids, train):
    data, (pair, peers) = book
    cal = pair[0]
    panel = cal[min(cal)]["ticks"].keys()
    other = peers[min(peers)]["ticks"].keys()
    if (
        panel != ids.keys()
        or panel & other
        or {len(panel), len(other)} != {16, 52}
        or cal.keys() != peers.keys()
    ):
        raise ValueError("invalid peer partition")
    rows = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        yes, out = (ballot(b, m, info["issued_on"]) for b in (cal, peers))
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            prob = Fraction(0)
            if c["forecast_sign"]["B"] > 0:
                flags, prob = decide(
                    len(panel) - 1, len(other), len(yes - {k}), len(out)
                )
                p.update({a: -d / 2 for a, flag in flags.items() if flag})
            cells[k] = {**project(c, p), "year_end": str(m)[:7], "prob": prob}
        rows.append({"origin": t, "cities": cells})
    return rows


def audit(rows):
    by = defaultdict(list)
    events = []
    last = {}
    expected = Fraction(0)
    flips = Fraction(0)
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
            expected -= c["observed_sign"] * c["prob"]
            flips += c["prob"]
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
        "random_mean": {"actions": float(flips), "net": float(expected)},
        "slices": {
            tag: {a: paired(cs, a, "N") for a in ARMS[1:]} for tag, cs in by.items()
        },
    }


def extra_checks(stats, transfer, checks):
    prior.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        diff = a["pairs"]["B-A"]
        checks[name + "_vs_A"] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
        checks[name + "_vs_random"] = (
            a["pairs"]["B-D"]["net"] > a["audit"]["random_mean"]["net"]
        )
    return {}
