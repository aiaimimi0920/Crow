"""Evaluate the supply chain as a leading signal, not an inventory accounting identity."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_pmi_once import prices
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
FIELDS = ("starts", "construction", "completed")


def supply(row):
    if row is None:
        return (0, 0, 0)
    sales = row["residential_yoy_tenths"]
    diff = [sales - row["residential_supply"][k][1] for k in FIELDS]
    return tuple(int(v > 1) - int(v < -1) for v in diff)


def change(cal, m, k, at):
    seq = prices(cal, m, k, 4, at)
    gap = seq[-1] - seq[0]
    return int(gap > 1) - int(gap < -1)


def majority(seq):
    return next((s for s in (-1, 1) if seq.count(s) * 2 > len(seq)), 0)


def flags(s, own, external, votes):
    both = own == external == s
    all_supply = all(v == s for v in votes)
    return {
        "A": both,
        "B": both and all_supply,
        "C": own == s and all_supply,
        "Y": all_supply,
        **{a: both and v == s for a, v in zip("PHR", votes, strict=True)},
    }


def replay(windows, clock, book, ids, train):
    data, (pair, peers, records) = book
    cal = pair[0]
    keys = peers[min(peers)]["ticks"].keys()
    if keys & ids.keys() or cal.keys() != peers.keys():
        raise ValueError("unmatched or overlapping peer market")
    out = []
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        m = date.fromisoformat(info["reference_month"] + "-01")
        at = info["issued_on"]
        r = latest(records, t, at)
        votes = supply(r)
        stamp = [r["observation_month"], r["public_by_day"]] if r else None
        ready = add_months(m, -3) >= min(cal)
        external = majority([change(peers, m, u, at) for u in keys]) if ready else 0
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            s = -c["forecast_sign"]["B"]
            if ready and s:
                own = change(cal, m, k, at)
                decisions = flags(s, own, external, votes)
                p.update({a: -d / 2 for a, flag in decisions.items() if flag})
            cells[k] = {
                **project(c, p),
                "year_end": str(m)[:7],
                "report": [stamp, list(votes), external],
            }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    result = yearly.audit(rows)
    reports = []
    actions = defaultdict(list)
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        reports.append([t, *next(iter(cs.values()))["report"]])
        for c in cs.values():
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                actions["up" if p["B"] > 0 else "down"].append(c)
    result["reports"] = reports
    result["by_action"] = {
        name: paired(actions[name], "B", "D") for name in ("up", "down")
    }
    return result


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        diff = a["pairs"]["B-A"]
        checks[name + "_vs_A"] = diff["net"] > 0 and diff["mae_delta_pp"] <= 0
        checks[name + "_both_sides"] = all(
            a["audit"]["slices"][tag]["B"]["net"]
            >= a["audit"]["slices"][tag]["D"]["net"]
            for tag in ("rise", "fall")
        )
    return {}
