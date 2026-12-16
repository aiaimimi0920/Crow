"""Separate early and current published-price evidence for the same signing window."""

from datetime import date
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_fold_harness import project
from .city_resale_localcredit import prior
from .city_resale_misscope import majority
from .city_resale_signedrelease import SIGNING, view
from .city_resale_signrefill import CITY

ARMS = "FTSDPZL"


def price_flags(ticks):
    if len(ticks) != 5:
        raise ValueError("need t-6 through t-2")
    lo = [2 * v - 1 for v in ticks]
    hi = [2 * v + 1 for v in ticks]
    first = prod(hi[:3]) < 2000**3
    recent = prod(hi[-3:]) < 2000**3
    return {
        "F": first,
        "T": recent,
        "S": first and prod(lo[-2:]) > prod(hi[1:3]),
        "D": first and prod(hi[-2:]) < prod(lo[1:3]),
        "P": first and recent,
        "Z": first and prod(lo[-2:]) > 2000**2,
        "L": False,
    }


def prices(cal, k, t):
    m = date.fromisoformat(t).replace(day=1)
    seq = [cal[add_months(m, i)] for i in range(-6, -1)]
    if any(v["public_by_day"] >= t for v in seq):
        raise ValueError("price not frozen by initial issue")
    return [v["ticks"][k][0] for v in seq]


def predict(j, bearish, steady, loan, flags):
    return {
        key: -j / 2 if j < 0 and bearish and (loan or (steady and ok)) else j
        for key, ok in flags.items()
    }


def call(w, k, peers, cal, old, new, before, after):
    t = w["origin"]
    c = w["cities"][k]
    j = c["forecast_pct"]["J"]
    market, _, votes = peers[t]
    if (
        market["issued_on"] != w["issued_on"]
        or market["cities"][k]["forecast_pct"]["J"] != j
    ):
        raise ValueError("different signing panel")
    bearish = majority(votes, c["forecast_sign"]["J"]) == -1
    ticks = prices(cal, k, t)
    flags = price_flags(ticks)

    def actions(table, evidence):
        v = view(table[k], t, t, 1)
        if v.get("published", "") >= t:
            raise ValueError("late signing")
        steady = v.get("steady") == 1
        loan = evidence[k]["rise"] and evidence[k]["cross"]
        return predict(j, bearish, steady, loan, flags), steady, loan

    base = actions(old, before)[0]["F"]
    if base != c["forecast_pct"]["K"]:
        raise ValueError("different frozen K")
    result, steady, loan = actions(new, after)
    if k != CITY and result["F"] != base:
        raise ValueError("unexpected transfer")
    return result, {
        "origin": t,
        "city": k,
        "j": j,
        "bearish": bearish,
        "steady": steady,
        "credit": loan,
        "ticks": ticks,
        "active": "".join(a for a in ARMS if result[a] != j),
        "changed": result["F"] != base,
        "observed": c["observed_pct"],
    }


def replay(rows, peers, cal, old, new, loans, previous):
    ledger = []
    seq = []
    changes = []
    for w in rows:
        t = w["origin"]
        active = t >= "2021-07" and any(k in w["cities"] for k in SIGNING)
        if active:
            before, after = (prior(w, data, loans) for data in (old, new))
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            values = dict.fromkeys(ARMS, f["K"])
            if active and k in SIGNING:
                values, entry = call(w, k, peers, cal, old, new, before, after)
                if k == CITY:
                    changes.append((t, entry["changed"]))
                if entry["active"] or entry["changed"]:
                    ledger.append(entry)
            cells[k] = project(c, {**values, "K": f["K"], "N": f["N"]})
        seq.append({**w, "cities": cells})
    if changes != [(r["origin"], "S" in r["changed"]) for r in previous]:
        raise ValueError("different refill dates")
    return seq, ledger
