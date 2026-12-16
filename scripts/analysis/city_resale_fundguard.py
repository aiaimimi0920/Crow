"""Require local support for turns; forbid an error correction from changing direction."""

from collections import defaultdict

from . import city_resale_flowkernel as flow
from . import city_resale_fundoffset as prior
from .city_direction import direction
from .city_fold_harness import project
from .city_reversal_metrics import paired

ARMS = prior.ARMS
PAIRS = (*prior.PAIRS, "P-A", "H-A", "R-A")


def combine(f, mix, pace):
    a = f["A"]
    changed = {arm for arm in "CY" if f[arm] != a}
    if len(changed) == 2 and f["C"] != f["Y"]:
        raise ValueError("inconsistent deferrals")
    r = f["C"] if "C" in changed else f["Y"]
    if r != a and direction(r) != -direction(a):
        raise ValueError("not a reversal")
    h = f["B"] if direction(f["B"]) == direction(a) else a
    approved = r * f["U"] > 0 and not (pace and mix * pace < 0)
    p = r if approved else a
    b = p if p != a else h
    return {**f, "B": b, "H": h, "P": p, "R": r}, "".join(sorted(changed))


def replay(windows, clock, book, ids, train):
    rows = prior.replay(windows, clock, book, ids, train)
    for w in rows:
        for k, c in w["cities"].items():
            votes = c["votes"]
            p, tag = combine(c["forecast_pct"], votes["B"], votes["C"])
            w["cities"][k] = {**project(c, p), "fund_origin": tag}
    return rows


def audit(rows):
    out = prior.audit(rows)
    groups = defaultdict(list)
    for w in rows:
        for c in w["cities"].values():
            tag = c.get("fund_origin")
            f = c["forecast_pct"]
            if tag:
                groups[("kept_" if f["P"] != f["A"] else "blocked_") + tag].append(c)
            if f["P"] == f["B"]:
                continue
            if direction(f["P"]) != direction(f["B"]) or f["P"] != f["A"]:
                raise ValueError("direction affected by calibration")
            groups["wider" if abs(f["B"]) > abs(f["P"]) else "narrower"].append(c)
            mirror = 2 * f["P"] - f["B"]
            if direction(mirror) == direction(f["P"]):
                groups["matched"].append(project(c, {**f, "M": mirror}))
            else:
                groups["excluded"].append(c)
    out["attribution"] = {
        tag: paired(cs, "B", "M" if tag == "matched" else "A")
        for tag, cs in groups.items()
    }
    return out


def extra_checks(stats, transfer, checks):
    flow.extra_checks(stats, transfer, checks)
    for name, g in (("main", stats["joint"]), ("extra", transfer["market16"])):
        z = g["all"]
        checks.pop(name + "_static")
        checks[name + "_without_month"] = z["audit"]["funds"]["drop_month"] > 0
        checks[name + "_beats_controls"] = (
            min(z["pairs"]["B-" + arm]["net"] for arm in "CYR") > 0
        )
        matched = z["audit"]["attribution"].get("matched")
        checks[name + "_magnitude"] = bool(
            matched
            and matched["mae_delta_pp"] < 0
            and z["pairs"]["B-P"]["mae_delta_pp"] < 0
        )
    for g in (stats | transfer).values():
        for period in ("all", "recent"):
            z = g[period]
            if z["scores"]["B"]["hits"] != z["scores"]["P"]["hits"] or (
                z["scores"]["H"]["hits"] != z["scores"]["A"]["hits"]
            ):
                raise ValueError("direction control mismatch")
    return {}
