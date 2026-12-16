"""Audit financing thresholds against price-only and time-invariant controls."""

from collections import Counter
from math import fsum

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_carrycross import ARMS, replay
from .city_resale_mortgagecost import register
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, equal_slots, stress
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-rentturn-20261215-v1.json"
PARENT_SHA = "b2c78355fa8565990ef0ecc83c8ae8a488a62f326812338887cebf27158f36a0"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CARRYCROSS_PROTOCOL_20261215.md"
PROTOCOL_SHA = "dce3b9c0db614bef5b4fca58e4fd79e741960b66958318812516307672adf070"
RATES = "docs/analysis/six-month/CITY_RESALE_MORTGAGECOST_SOURCES_20261215.csv"


def fixed(rows):
    # Difference arrays on a 1 bp grid; no threshold is picked for inference.
    n = [0] * 1002
    net = [0] * 1002
    loss: list[list[float]] = [[] for _ in range(1002)]
    for w in rows:
        for c in w["cities"].values():
            if not c["span"]:
                continue
            lo, hi = c["span"]
            lo, hi = max(lo, 0), min(hi, 1000)
            if lo > hi:
                continue
            f = c["forecast_pct"]["L"]
            y = c["observed_pct"]
            amt = abs(-f / 2 - y) - abs(f - y)
            for i, sign in ((lo, 1), (hi + 1, -1)):
                n[i] += sign
                net[i] -= sign * c["observed_sign"]
                loss[i].append(sign * amt)
    curve = []
    count = gain = 0
    delta = 0.0
    for i in range(1001):
        count += n[i]
        gain += net[i]
        delta = fsum([delta, *loss[i]])
        curve.append([count, gain, delta if count else 0.0])
    return curve


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "active": sum(c["active"] for c in cs),
        "months": len(seq),
        "rates": sum(bool(w["rate"]) for w in seq),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def report(seq, members, prior):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    both = [w for w in rows if w["rate"] and w["rate"]["year"]]
    z = {
        "all": summary(rows),
        "recent": summary(rows[-70:]),
        "both": summary(both),
        "stress": stress(rows),
        "curve": fixed(rows),
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different scores")
    monthly: Counter[str] = Counter()
    rate: Counter[str] = Counter()
    for w in rows:
        for c in w["cities"].values():
            if changed(c, "P"):
                monthly[w["reference_month"]] -= c["observed_sign"]
                rate[w["rate"]["quarter"]] -= c["observed_sign"]
    z["stress"].update(
        by_release=dict(monthly),
        by_rate=dict(rate),
        without_release=monthly.total() - max([0, *monthly.values()]),
        without_rate=rate.total() - max([0, *rate.values()]),
    )
    moves = z["all"]["moves"]
    if z["curve"][500][:2] != [moves["F"]["n"], moves["F"]["net"]]:
        raise ValueError("broken grid anchor")
    z["fixed_at_least_dynamic"] = sum(
        gain >= moves["P"]["net"]
        and value
        <= z["all"]["n"]
        * (z["all"]["scores"]["P"]["mae_pp"] - z["all"]["scores"]["L"]["mae_pp"])
        + 1e-9
        for _, gain, value in z["curve"]
    )
    return z


def passes(z, k):
    if not gate(z, False):
        return False
    moves = z["all"]["moves"]
    return k not in ("other48", "market16") or (
        moves["P"]["net"]
        > max(z["all"]["equal_expected_net"], *(moves[a]["net"] for a in "DYQF"))
        and all(
            z["stress"][key] > 0
            for key in ("spaced", "two_months", "without_release", "without_rate")
        )
    )


def simultaneous(results):
    curves = [
        g["results"][key]["curve"]
        for g in results.values()
        for key in ("primary", "other48", "market16")
    ]
    return [
        i
        for i in range(1001)
        if all(curve[i][1] > 0 and curve[i][2] <= 0 for curve in curves)
    ]


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    rates = register(_verified(ROOT / RATES, doc["sources"][RATES]))
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if min(v["retrieved"][:10] for v in rates.values()) <= max(
            w["issued_on"] for w in g["windows"]
        ):
            raise ValueError("review actual windows")
        tape = replay(
            g["windows"], cal, prices, rates, {"initial": 2, "revision": 1}[s]
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            out["checks"][k] = passes(z, k)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_carrycross"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False, simultaneous_hindsight_bp=simultaneous(results)
    )
    return final


if __name__ == "__main__":
    run(build)
