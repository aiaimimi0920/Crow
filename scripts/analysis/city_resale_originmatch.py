"""Compare early overrides with contemporaneous controls before looking at payoffs."""

from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from statistics import mean

from . import city_resale_origintrace as trace
from .city_resale_edgeecho import match
from .city_resale_flatfill import history
from .city_resale_originclock import signal
from .city_resale_originpulse import source
from .city_resale_votetwin import CLOCK


def opportunity(prior, early, late, votes, amount):
    n = late["N"]
    if prior * n != -1 or early["N"] != n or early["U"] != n:
        return None
    kind = source(late, early, prior, votes)
    if kind not in (None, "fund") or not early["A"] or not late["A"]:
        raise ValueError("unexpected control path")
    return {
        "side": n,
        "fund": kind == "fund",
        "treated": early["A"] != n,
        "aligned": late["A"] == n,
        "amount": abs(amount),
        "first": next((a for a in "XZBLJA" if early[a] != n), None),
    }


def assign(pool):
    counts = Counter((r["side"], r["fund"], r["treated"]) for r in pool.values())
    for r in pool.values():
        other = counts[r["side"], r["fund"], not r["treated"]]
        flags = ""
        if not r["fund"] and r["treated"] and r["aligned"]:
            flags = "PB" if other else "B"
        if r["fund"] and not r["treated"] and not r["aligned"]:
            flags = "CD" if other else "D"
        r.update(others=other, actions=flags)


def candidates(panel, paths, reports, i):
    prior, w = panel["initial"]["windows"][i - 1 : i + 1]
    prev = panel["revision"]["windows"][i - 1]
    match(w, prev)
    if prior["origin"] != prev["origin"] or prior["issued_on"] >= prev["issued_on"]:
        raise ValueError("invalid initial to revision clocks")
    votes, day = signal(reports, w)
    selected = {}
    for group in ("joint", "market16"):
        pool = {}
        for k in panel["initial"]["groups"][group]:
            old = paths["revision"][prev["origin"], k]
            new = paths["initial"][w["origin"], k]
            r = opportunity(
                prior["cities"][k]["forecast_sign"]["N"],
                old,
                new,
                votes,
                prev["cities"][k]["forecast_pct"]["N"],
            )
            if r:
                pool[k] = dict(r, published=day, early_day=prev["issued_on"])
        assign(pool)
        if selected.keys() & pool.keys():
            raise ValueError("overlapping groups")
        selected.update(pool)
    return selected


def replay(panel, cal, stage, paths, reports):
    tape = []
    initial = stage == "initial"
    for i, w in enumerate(panel[stage]["windows"]):
        history(cal, w, 2 if initial else 1)
        pool = candidates(panel, paths, reports, i) if initial and i >= 20 else {}
        cells = {k: trace.apply(c, pool.get(k)) for k, c in w["cities"].items()}
        tape.append({**{x: w[x] for x in CLOCK}, "cities": cells})
    return tape


def reversals(rows, key):
    return Fraction(sum(r["side"] * r[key] == -1 for r in rows), len(rows))


def nearest(treated, controls):
    def one(row):
        a = Decimal(str(row["amount"]))
        distances = [abs(Decimal(str(r["amount"])) - a) for r in controls]
        best = min(distances)
        tied = [r for d, r in zip(distances, controls, strict=True) if d == best]
        return reversals([row], "current") - reversals(tied, "current")

    return mean(map(one, treated))


def outcomes(rows):
    y = Counter(r["side"] * r["current"] for r in rows)
    return {"n": len(rows), "reverse": y[-1], "flat": y[0], "continue": y[1]}


def stability(gaps):
    if not gaps:
        return None
    gains = [v for _, v in gaps]
    years = {t[:4] for t, _ in gaps}
    remaining = (
        [mean(v for t, v in gaps if t[:4] != y) for y in years]
        if len(years) > 1
        else []
    )
    return {
        "gap": float(mean(gains)),
        "win": sum(x > 0 for x in gains),
        "tie": gains.count(0),
        "loss": sum(x < 0 for x in gains),
        "drop_best": float(mean(sorted(gains)[:-1])) if len(gains) > 1 else None,
        "drop_year": float(min(remaining)) if remaining else None,
    }


def paired(rows):
    strata = defaultdict(list)
    for r in rows:
        strata[r["origin"], r["side"]].append(r)
    ledger, gaps, early, close = [], [], [], []
    missing = Counter()
    for (t, side), group in sorted(strata.items()):
        x = [r for r in group if r["treated"]]
        y = [r for r in group if not r["treated"]]
        if any(r["others"] != (len(y) if r["treated"] else len(x)) for r in group):
            raise ValueError("different control set")
        entry = {
            "origin": t,
            "side": side,
            "treated": outcomes(x),
            "controls": outcomes(y),
        }
        ledger.append(entry)
        if not x or not y:
            missing["treated" if x else "controls"] += len(group)
            continue
        gap = reversals(x, "current") - reversals(y, "current")
        before = reversals(x, "previous") - reversals(y, "previous")
        distance = nearest(x, y)
        gaps.append((t, gap))
        early.append((t, before))
        close.append((t, distance))
        entry.update(gap=float(gap), early=float(before), nearest=float(distance))
    return {
        "strata": ledger,
        "matched": len(gaps),
        "unmatched": dict(missing),
        "eligible": outcomes(rows),
        "interventions": outcomes([r for r in rows if r["treated"]]),
        "first": dict(Counter(r["first"] for r in rows if r["treated"])),
        "current": stability(gaps),
        "previous": stability(early),
        "nearest": stability(close),
    }
