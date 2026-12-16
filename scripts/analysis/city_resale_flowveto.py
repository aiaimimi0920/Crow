"""Audit dissent on double reversals, with fixed conservative magnitudes."""

from collections import Counter, defaultdict
from statistics import mean

from . import city_resale_flowanchor as prior
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_carryimpulse import impulse
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS
KNOWN = {"2015-07", "2021-10"}


def decide(f, votes):
    d = f["D"]
    out = dict.fromkeys(ARMS, d)
    out.update(N=f["N"], A=f["B"], P=f["P"])
    if f["P"] == d:
        return out, None
    side = direction(f["P"])
    if side * direction(d) != -1 or side != direction(f["Y"]):
        raise ValueError("not a double reversal")
    small = side * min(abs(f[k]) for k in "DPY")
    yes = votes[:3].count(side) if votes else 0
    no = votes[:3].count(-side) if votes else 0
    if (yes == 3) != (f["B"] != d):
        raise ValueError("inconsistent three-vote rule")
    if no < 3:
        out["Y"] = small
        if votes:
            out.update(B=small, C=f["P"])
        if yes >= 2:
            out["H"] = small
        if yes == 3:
            out["R"] = small
    tag = (
        "missing"
        if votes is None
        else "old"
        if yes == 3
        else "new"
        if no == 3
        else "mixed"
    )
    return out, tag


def replay(windows, clock, book, ids, train):
    data, (_, _, records) = book
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        votes, stamp = impulse(records, clock[t])
        if (
            data[0] != "initial"
            or not stamp
            or stamp[-1] != clock[t]["reference_month"]
        ):
            votes = None
        cells = {}
        for k, c in w["cities"].items():
            f, tag = decide(c["forecast_pct"], votes)
            cells[k] = {**project(c, f), "ballot": tag}
        out.append({"origin": t, "cities": cells})
    return out


def concentration(rows, arm):
    months = defaultdict(list)
    for w in rows:
        t = w["origin"][:7]
        for c in w["cities"].values():
            p = c["forecast_sign"]
            if p[arm] != p["D"]:
                months[t].append(c)
    if not months:
        return None
    ranked = sorted(months, key=lambda t: (-len(months[t]), t))[:2]
    rates = [paired(cs, arm, "D")["net"] / len(cs) for cs in months.values()]

    def omit(drop):
        return paired(
            [
                c
                for w in rows
                if w["origin"][:7] not in drop
                for c in w["cities"].values()
            ],
            arm,
            "D",
        )

    return {
        "counts": dict(Counter(direction(v) for v in rates)),
        "mean_per_month": mean(rates),
        "largest": ranked,
        "without_largest": omit(ranked),
        "without_known": omit(KNOWN),
    }


def audit(rows):
    by = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            if c.get("ballot"):
                by[c["ballot"]].append(c)
    return {
        **yearly.audit(rows),
        "evidence": {k: paired(cs, "P", "D") for k, cs in by.items()},
        "clusters": {a: concentration(rows, a) for a in "BAPYH"},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        if not a["audit"]["evidence"]:
            continue
        cluster = a["audit"]["clusters"]["B"]
        for key in ("without_largest", "without_known"):
            checks[name + "_" + key] = bool(
                cluster
                and cluster[key]["net"] > 0
                and cluster[key]["mae_delta_pp"] <= 0
            )
        for arm in "AP":
            delta = a["pairs"]["B-" + arm]
            checks[name + "_vs_" + arm] = (
                delta["net"] > 0 and delta["mae_delta_pp"] <= 0
            )
    return {}
