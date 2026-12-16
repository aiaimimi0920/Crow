"""Verify a new direction against two separately published year-on-year factors."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_rolloff as trend
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_netflat import certain
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def reports(records, w):
    cur = latest(records, w["origin"], w["issued_on"])
    if cur is None:
        return None
    prior = add_months(date.fromisoformat(cur["observation_month"] + "-01"), -12)
    old = next(
        (
            r
            for r in records
            if r["observation_month"] == str(prior)[:7]
            and r["public_by_day"] < w["issued_on"]
        ),
        None,
    )
    if old is None:
        return None
    return old, cur


def factors(row, supply):
    values = [row[k + "_yoy_tenths"] for k in ("residential", "deposit", "mortgage")]
    values.append(row["residential_supply"][supply][1])
    return [v + 1000 if v is not None else None for v in values]


def lead(pair, s):
    if not pair:
        return {"A"}
    old, new = pair
    a, b = (factors(r, "starts") for r in pair)
    if None in a or None in b:
        return {"A"}
    evidence = [certain(p) == s for p in zip(a, b, strict=True)]
    votes = {"A"}
    if all(evidence):
        votes.update("BR")
    if all(evidence[:-1]):
        votes.add("C")
        if certain([factors(r, "completed")[-1] for r in (old, new)]) == s:
            votes.add("H")
    if all((v - 1000) * s > 0 for v in b):
        votes.add("Y")
        if all((v - 1000) * s > 0 for v in a):
            votes.add("P")
    return votes


def replay(windows, clock, book, ids, train):
    data, (pair, _, records) = book
    out = []
    prev = {}
    for w in trend.replay(windows, clock, (data, pair), ids, train):
        t = w["origin"]
        info = clock[t]
        evidence = reports(records, info)
        stamp = (
            [[r["observation_month"], r["public_by_day"]] for r in evidence]
            if evidence
            else None
        )
        votes = {s: lead(evidence, s) for s in (-1, 1)}
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["B"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            s = -c["forecast_sign"]["B"]
            if k in prev and s and prev[k]["forecast_sign"]["B"] == s:
                hold = prev[k]["forecast_pct"]["B"]
                p.update({a: -d / 2 if a == "R" else hold for a in votes[s]})
            cells[k] = {
                **project(c, p),
                "year_end": info["reference_month"],
                "reports": stamp,
            }
        out.append({"origin": t, "cities": cells})
        prev = w["cities"]
    return out


def audit(rows):
    result = yearly.audit(rows)
    by = defaultdict(list)
    stamps = {}
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        stamps[t] = next(iter(w["cities"].values()))["reports"]
        for c in w["cities"].values():
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                by["restore_up" if p["B"] > 0 else "restore_down"].append(c)
                by["both" if p["P"] == p["B"] else "mixed"].append(c)
    return {
        **result,
        "stamps": stamps,
        "action": {k: paired(cs, "B", "D") for k, cs in by.items()},
    }


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        for arm in "ACY":
            checks[name + "_vs_" + arm] = a["pairs"]["B-" + arm]["net"] > 0
        checks[name + "_both_sides"] = all(
            a["audit"]["slices"][tag]["B"]["net"]
            >= a["audit"]["slices"][tag]["D"]["net"]
            for tag in ("rise", "fall")
        )
    return {}
