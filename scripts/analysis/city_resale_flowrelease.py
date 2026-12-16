"""A distinct later release clock, never a backfill into the first revision."""

from collections import Counter, defaultdict
from datetime import date, timedelta

from . import city_resale_alignedflow as baseline
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_resale_carryimpulse import impulse
from .city_reversal_metrics import paired

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def later(w, records, revision):
    if not revision:
        return None
    target = w["reference_month"]
    r = next((v for v in records if v["observation_month"] == target), None)
    if r is None or r["public_by_day"] < w["issued_on"]:
        return None
    day = date.fromisoformat(r["public_by_day"]) + timedelta(days=1)
    if str(day)[:7] != w["origin"][:7]:
        return None
    now = {**w, "issued_on": str(day)}
    votes, stamp = impulse(records, now)
    lag = (day - date.fromisoformat(w["issued_on"])).days
    return {
        "first": w["issued_on"],
        "published": r["public_by_day"],
        "review": str(day),
        "days": lag,
        "votes": votes if stamp and stamp[1] == target else None,
    }


def apply(c, delay):
    f = c["forecast_pct"]
    p = dict.fromkeys(ARMS, f["B"])
    p.update(N=f["N"], D=f["D"], A=f["P"], Y=f["P"])
    if delay is None:
        return p
    if f["B"] != f["D"]:
        raise ValueError("later bulletin used in the original call")
    votes = delay["votes"]
    if votes and f["R"] != f["D"]:
        s = c["forecast_sign"]["R"]
        if all(v == s for v in votes[:3]):
            p["B"] = f["R"]
            p["H" if delay["days"] == 1 else "P"] = f["R"]
            p["R"] = -f["D"] / 2
            if votes[-1] == s:
                p["A"] = f["R"]
    return p


def replay(windows, clock, book, ids, train):
    data, (_, _, records) = book
    out = []
    for w in baseline.replay(windows, clock, book, ids, train):
        t = w["origin"]
        delay = later(clock[t], records, data[0] == "revision")
        cells = {
            k: {**project(c, apply(c, delay)), "review": delay}
            for k, c in w["cities"].items()
        }
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    result = yearly.audit(rows)
    delays = {}
    actions = []
    groups = defaultdict(list)
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        cs = w["cities"]
        info = next(iter(cs.values()))["review"]
        if info:
            delays[t] = info
        for k, c in cs.items():
            p = c["forecast_sign"]
            if p["B"] != p["D"]:
                delay = info["days"] if info else 0
                actions.append(
                    [c["year_end"], k, delay, p["B"], p["B"] * c["observed_sign"]]
                )
                groups[
                    "original" if not delay else "same_day" if delay == 1 else "later"
                ].append(c)
    return {
        **result,
        "delays": delays,
        "actions": actions,
        "parts": {tag: paired(cs, "B", "D") for tag, cs in groups.items()},
    }


def reconcile(initial, revision):
    early = {(m, k): (days, s, y) for m, k, days, s, y in revision}
    parts = defaultdict(Counter)
    for m, k, days, s, y in initial:
        if days:
            raise ValueError("delayed initial call")
        if not "2013-04" <= m <= "2026-02":
            continue
        e = early.get((m, k))
        if e and not e[0]:
            continue
        name = "absent" if not e else "recovered" if s == e[1] else "opposite"
        row = parts[name]
        row["n"] += 1
        row["initial_net"] += y
        if e:
            row["review_net"] += e[2]
            row["changed"] += int(y != e[2])
    return dict(parts)


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        if a["audit"]["delays"]:
            delta = a["pairs"]["B-C"]
            checks[name + "_vs_first"] = delta["net"] > 0 and delta["mae_delta_pp"] <= 0
    return {}
