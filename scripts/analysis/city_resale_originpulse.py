"""Can the newly published resale move confirm a reversal before we defer it?"""

from datetime import date

from src.analysis.six_month.contracts import add_months

from . import city_resale_origintrace as trace
from .city_resale_carryimpulse import impulse
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_tailturn import summarize
from .city_resale_votetwin import CLOCK


def source(current, earlier, prior, votes):
    n = current["N"]
    fund = bool(votes and n * prior == -1 and all(x == prior for x in votes[:3]))
    hold = earlier["U"] * earlier["N"] == -1 and earlier["U"] * n == -1
    if hold and earlier["U"] != prior:
        raise ValueError("unmatched prior issue")
    if current["U"] != (-n if fund or hold else n):
        raise ValueError("funding attribution mismatch")
    if hold:
        return "both" if fund else "hold"
    return "fund" if fund else None


def flags(n, tick, quarter, year):
    if n not in (-1, 1):
        raise ValueError("non-directional anchor")
    supports = n * (tick - 1000) > 0
    short = supports and quarter is not None and n * (tick - quarter) > 1
    both = short and year is not None and n * (tick - year) > 1
    return (
        ("P" if both else "") + ("B" if supports else "") + ("C" if short else "") + "D"
    )


def event(path, kind, prices):
    side = path["N"]
    if side * path["U"] != -1 or any(path[a] != -side for a in "XZBLJA"):
        return None
    if not kind:
        raise ValueError("missing intervention source")
    return {"actions": flags(side, *prices), "kind": kind, "prices": prices}


def observations(cal, month, day, city):
    ticks = []
    for lag in (0, 3, 12):
        row = cal.get(add_months(month, -lag))
        if row and row[0] > day:
            raise ValueError("price not yet published")
        ticks.append(row[1].get(city) if row else None)
    if ticks[0] is None:
        raise ValueError("missing current price")
    return ticks


def replay(panel, cal, stage, indices, reports):
    first = stage == "initial"
    tape = []
    for i, w in enumerate(panel[stage]["windows"]):
        m = history(cal, w, 2 if first else 1)[-1]
        at = date.fromisoformat(w["issued_on"])
        ready = i >= 19 + int(first)
        if ready and first:
            prev = panel["revision"]["windows"][i - 1]
            match(w, prev)
            prior = panel["initial"]["windows"][i - 1]
            if (
                prior["origin"] != prev["origin"]
                or prior["issued_on"] >= prev["issued_on"]
            ):
                raise ValueError("bad previous issue clock")
            votes, months = impulse(reports, w)
            if not months or months[-1] != w["reference_month"]:
                votes = None
        cells = {}
        for k, c in w["cities"].items():
            info = None
            if ready:
                path = indices[stage][w["origin"], k]
                kind = "revision"
                if first:
                    old = indices["revision"][prev["origin"], k]
                    kind = source(
                        path, old, prior["cities"][k]["forecast_sign"]["N"], votes
                    )
                info = event(path, kind, observations(cal, m, at, k))
            cells[k] = trace.apply(c, info)
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tape


def audit(seq, keys, cal):
    z = trace.audit(seq, keys, cal)
    rows = z["ledger"]
    for kind in ("fund", "hold", "both", "revision", "fund_outside"):
        selected = [
            r
            for r in rows
            if r["kind"] == kind
            or (
                kind == "fund_outside"
                and r["kind"] == "fund"
                and trace.clean(r["origin"])
                and not "2018-08" <= r["origin"][:7] <= "2021-05"
            )
        ]
        z[kind] = {a: summarize(selected, a) for a in "PBCD"}
    return z
