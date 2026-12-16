"""Distinguish a slowing year-to-date rate from the two-year published level."""

from collections import defaultdict
from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_carrycycle as prior
from . import city_resale_twinyear as yearly
from .city_fold_harness import project
from .city_reversal_metrics import paired
from .run_city_buyer_funds import latest

ARMS = yearly.ARMS
PAIRS = yearly.PAIRS


def impulse(records, w):
    r = latest(records, w["origin"], w["issued_on"])
    if r is None:
        return None, None
    m = date.fromisoformat(r["observation_month"] + "-01")
    prev = add_months(m, -1)
    if prev.year != m.year:
        return None, None
    older = next(
        (
            v
            for v in records
            if v["observation_month"] == str(prev)[:7]
            and v["public_by_day"] < w["issued_on"]
        ),
        None,
    )
    if not older:
        return None, None
    old = prior.factors(older, "starts")
    new = prior.factors(r, "starts")
    stamp = [older["observation_month"], r["observation_month"]]
    if None in old or None in new:
        return None, stamp
    return [
        int(b > a + 1) - int(a > b + 1) for a, b in zip(old, new, strict=True)
    ], stamp


def decide(s, hold, votes):
    if votes is None:
        status = "missing"
    elif all(v == s for v in votes[:3]):
        status = "old"
    elif all(v == -s for v in votes[:3]):
        status = "new"
    else:
        status = "split"
    old = status == "old"
    all4 = old and votes[-1] == s
    return {
        "A": hold,
        "B": hold and old,
        "C": old,
        "Y": all4,
        "P": hold and all4,
        "H": hold and status != "new",
        "R": hold and old,
    }, status


def replay(windows, clock, book, ids, train):
    _, (_, _, records) = book
    out = []
    prev = {}
    for w in prior.replay(windows, clock, book, ids, train):
        t = w["origin"]
        votes, stamp = impulse(records, clock[t])
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            d = f["D"]
            p = dict.fromkeys(ARMS, d)
            p.update(N=f["N"])
            s = -c["forecast_sign"]["D"]
            tag = None
            if k in prev and s and prev[k]["forecast_sign"]["D"] == s:
                hold = c["forecast_sign"]["B"] == s
                actions, status = decide(s, hold, votes)
                if hold:
                    tag = status
                p.update(
                    {
                        a: -d / 2 if a == "R" else prev[k]["forecast_pct"]["D"]
                        for a, v in actions.items()
                        if v
                    }
                )
            cells[k] = {**project(c, p), "tag": tag, "consecutive": stamp}
        prev = w["cities"]
        out.append({"origin": t, "cities": cells})
    return out


def audit(rows):
    result = yearly.audit(rows)
    tags = defaultdict(list)
    stamps = {}
    for w in rows:
        t = w["origin"]
        if t < "2013-05-01":
            continue
        stamps[t] = next(iter(w["cities"].values()))["consecutive"]
        for c in w["cities"].values():
            if c["tag"]:
                tags[c["tag"]].append(c)
                tags[t[:4] + "/" + c["tag"]].append(c)
    return {
        **result,
        "stamps": stamps,
        "components": {k: paired(cs, "A", "D") for k, cs in tags.items()},
    }


def extra_checks(stats, transfer, checks):
    return prior.extra_checks(stats, transfer, checks)
