"""Identify the decision that differs between equal price vintages."""

from collections import Counter, defaultdict

from . import city_resale_flowrelease as prior
from . import city_resale_twinyear as yearly
from .city_direction import direction
from .city_fold_harness import project
from .city_resale_carryimpulse import impulse

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def agreement(votes):
    if votes and votes[0] and votes[:3] == [votes[0]] * 3:
        return votes[0]
    return 0


def choose(f, initial, last_n, side, delayed):
    d = f["D"]
    p = dict.fromkeys(ARMS, d)
    p.update(N=f["N"], C=f["C"], A=f["B"])
    if direction(d) * direction(initial) == -1:
        p["R"] = initial
        if direction(initial) == side:
            p["B"] = initial
            if not delayed:
                p["Y"] = initial
            if direction(last_n) == side:
                p["H"] = initial
    if direction(last_n) == side and direction(d) * side == -1:
        p["P"] = last_n
    return p


def replay(windows, clock, book, ids, train):
    data, (_, _, records) = book
    stage, seq, panels = data
    revision = stage == "revision"
    initial = {}
    if revision:
        rows = panels["simple" if windows is panels["current"] else "joint"]
        initial = {w["origin"]: w["cities"] for w in rows}
        if any(
            w["issued_on"] >= clock[w["origin"]]["issued_on"] for w in seq["initial"]
        ):
            raise ValueError("unavailable initial call")
    prev = {}
    out = []
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        info = clock[t]
        delay = next(iter(w["cities"].values()))["review"]
        votes, stamp = impulse(records, info)
        side = agreement(votes) if stamp and stamp[1] == info["reference_month"] else 0
        if delay:
            side = agreement(delay["votes"])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            old = prev[k]["forecast_pct"] if k in prev else {"D": 0, "N": 0}
            anchor = initial[t][k]["forecast_pct"]["N"] if revision else old["N"]
            p = choose(f, anchor, old["N"], side, delay)
            if not revision and p["B"] != p["A"]:
                raise ValueError("initial rule changed")
            cells[k] = {
                **project(c, p),
                "trace": [direction(old["N"]), direction(old["D"]), side],
            }
        prev = w["cities"]
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    tape = []
    for w in rows:
        if w["origin"] < "2013-05-01":
            continue
        for k, c in w["cities"].items():
            p = c["forecast_sign"]
            tape.append(
                [
                    c["year_end"],
                    k,
                    p["N"],
                    p["D"],
                    *c["trace"],
                    p["A"],
                    p["B"],
                    c["observed_sign"],
                ]
            )
    return {**yearly.audit(rows), "tape": tape}


def reason(expected, n, d):
    if d == expected:
        return "match"
    return "hold" if n == expected else "N"


def explain(late, early, expected):
    by = defaultdict(Counter)
    lookup = {(m, k): row for m, k, *row in early}
    if len(lookup) != len(early) or len({(m, k) for m, k, *_ in late}) != len(late):
        raise ValueError("duplicate price month")
    for m, k, _, base, _, _, _, a, _, y in late:
        if not "2013-04" <= m <= "2026-02" or base == a:
            continue
        n, d, last_n, last_d, side, prior_call, b, target = lookup[m, k]
        if prior_call != d:
            continue
        now = reason(base, n, d)
        old = reason(a, last_n, last_d)
        if now == old == "match" and side == a:
            raise ValueError("unexplained missing action")
        group = by[f"current:{now}/previous:{old}/flow:{int(side == a)}"]
        group["n"] += 1
        group["initial_net"] += a * y
        group["revision_support"] += a * target
        group["D_correct"] += int(d == target)
        group["D_already_agrees"] += int(d == a)
        group["recovered"] += int(b == a and d != b)
        group["B_net"] += int(b == target) - int(d == target)
    for field in ("n", "initial_net"):
        if sum(g[field] for g in by.values()) != expected.get(field, 0):
            raise ValueError("different initial-only decisions")
    return dict(by)


def extra_checks(stats, transfer, checks):
    yearly.extra_checks(stats, transfer, checks)
    for name, g in {**stats, **transfer}.items():
        a = g["all"]
        if a["audit"]["tape"][0][0] == "2013-04":
            delta = a["pairs"]["B-A"]
            checks[name + "_vs_review"] = (
                delta["net"] > 0 and delta["mae_delta_pp"] <= 0
            )
    return {}
