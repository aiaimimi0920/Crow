"""Contrast two pre-existing city rosters on the same eligible forecast origins."""

from collections import Counter
from fractions import Fraction
from math import prod

from src.analysis.six_month.contracts import add_months

from .city_resale_centres import ROSTER
from .city_resale_flatfill import history
from .city_resale_yearmean import update


def changes(paths):
    if any(len(x) != 6 for x in paths.values()):
        raise ValueError("missing price month")
    return {
        k: int(prod(x[3:]) > 1000**3) - int(prod(x[:3]) > 1000**3)
        for k, x in paths.items()
    }


def vote(city, delta, regions, roster):
    def part(same):
        values = [
            v
            for k, v in delta.items()
            if regions[k] != regions[city]
            and ((city in roster) == (k in roster)) == same
        ]
        if not values:
            raise ValueError("no external cohort")
        return [sum(values), len(values)]

    return {"member": city in roster, "own": part(True), "other": part(False)}


def flags(info):
    if info is None:
        return "PABCD"
    x, y = (Fraction(*info[k]) for k in ("own", "other"))
    veto = x > 0 >= y, False, x > y, x > 0, info["member"]
    return "".join(a for a, v in zip("PABCD", veto, strict=True) if not v)


def replay(g, cal, lag, regions):
    counts = [len(ROSTER & set(g["groups"][k])) for k in ("joint", "market16")]
    if counts != [22, 12] or len(ROSTER) != 34:
        raise ValueError("different city roster")
    tape = []
    for w in g["windows"]:
        m = history(cal, w, lag)[-1]
        delta = None
        if w["origin"] >= "2015-01-01":
            days = [add_months(m, j) for j in range(-5, 1)]
            if any(
                str(cal[d][0]) > w["issued_on"]
                or not regions.keys() <= cal[d][1].keys()
                for d in days
            ):
                raise ValueError("missing or late cohort prices")
            delta = changes({k: [cal[d][1][k] for d in days] for k in regions})
        cells = {}
        for k, c in w["cities"].items():
            active = "A" in c["flags"]
            info = (
                vote(k, delta, regions, ROSTER)
                if delta is not None and active
                else None
            )
            cells[k] = {
                **update(c, flags(info) if active else ""),
                "mix": info,
                "raw_action": c["raw_action"],
            }
        tape.append({**w, "cities": cells})
    return tape


def match_batches(main, other):
    result = Counter()
    pooled = Fraction()
    stratified = Fraction()
    for a, b in zip(main, other, strict=True):
        for member, sign in b:
            peers = [v for m, v in a if m == member]
            if not peers:
                result.update(unmatched=1, unmatched_net=sign)
                continue
            result.update(matched=1, matched_net=sign)
            pooled += Fraction(sum(v for _, v in a), len(a))
            stratified += Fraction(sum(peers), len(peers))
    return {"counts": result, "pooled": float(pooled), "stratified": float(stratified)}


def composition(tape, groups, raw):
    by = {}
    totals = {}
    for name in ("joint", "market16"):
        rows = []
        split = {"inside": Counter(), "outside": Counter()}
        for w in tape:
            if w["origin"] < "2015-01-01":
                continue
            batch = []
            for k in groups[name]:
                c = w["cities"][k]
                if not (c["raw_action"] if raw else "A" in c["flags"]):
                    continue
                gain = -c["observed_sign"]
                batch.append((k in ROSTER, gain))
                split["inside" if k in ROSTER else "outside"].update(n=1, net=gain)
            rows.append(batch)
        by[name] = rows
        totals[name] = split
    return {"totals": totals, **match_batches(by["joint"], by["market16"])}


def audit(seq, members):
    out = Counter()
    for w in seq:
        for k in members:
            c = w["cities"][k]
            if not c["mix"]:
                continue
            gain = -c["observed_sign"]
            for a in c["flags"]:
                out[a] += gain
                out[a + "_n"] += 1
    return out
