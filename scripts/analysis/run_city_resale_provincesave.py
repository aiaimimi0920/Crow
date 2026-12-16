"""Paired evaluation with one common decision per province-report vintage."""

from collections import Counter
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_provinceflow import CITIES, PROVINCE
from .city_resale_provincesave import ARMS, DIGEST, load, replay
from .city_resale_provincesave_source import OUTPUT
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, equal_slots, stress
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-carrycross-20261215-v1.json"
PARENT_SHA = "71e0725376ded6023cde7d66d6d28e8369d30a41198d630ecfe586c71e1df844"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PROVINCESAVE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "22c6855f9cd483b7332096e6f22e7b1a02f53458f6985f4945cfb9261db47c38"


def province(seq, p):
    states: Counter[str] = Counter()
    misses: Counter[str] = Counter()
    gains: Counter[str] = Counter()
    moves = []
    for w in seq:
        for k, c in w["cities"].items():
            if not c["bull"] or PROVINCE.get(k, "outside") != p:
                continue
            states[c["state"]] += 1
            if c["observed_sign"] < 0:
                misses[c["state"]] += 1
            if c["eligible"]:
                gains[w["reports"][p]["month"]] -= c["observed_sign"]
                if changed(c, "P"):
                    moves.append(c)
    return {
        "states": dict(states),
        "misses": dict(misses),
        "reports": len(gains),
        "batch_ceiling": sum(max(v, 0) for v in gains.values()),
        "moves": paired(moves, "P", "L"),
    }


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "regions": {p: province(seq, p) for p in (*CITIES, "outside")},
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different benchmark")
    monthly: Counter[str] = Counter()
    releases: Counter[str] = Counter()
    for w in seq:
        for k, c in w["cities"].items():
            if changed(c, "P"):
                p = PROVINCE[k]
                monthly[w["origin"]] -= c["observed_sign"]
                releases[p + w["reports"][p]["month"]] -= c["observed_sign"]
    z["stress"].update(
        by_origin=dict(monthly),
        by_report=dict(releases),
        without_origin=monthly.total() - max([0, *monthly.values()]),
        without_report=releases.total() - max([0, *releases.values()]),
    )
    return z


def passes(z):
    moves = z["all"]["moves"]
    return (
        gate(z, False)
        and moves["P"]["net"]
        > max(moves["D"]["net"], moves["C"]["net"], z["all"]["equal_expected_net"])
        and all(
            z["stress"][key] > 0
            for key in ("spaced", "two_months", "without_origin", "without_report")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, OUTPUT: DIGEST})
    path = "scripts/analysis/city_resale_provincesave_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    balances = load()
    first = min(v["taken"][:10] for b in balances.values() for v in b.values())
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if first <= max(w["issued_on"] for w in g["windows"]):
            raise ValueError("review actual windows")
        tape = replay(
            g["windows"], cal, prices, balances, {"initial": 2, "revision": 1}[s]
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
            if k in ("primary", "joint", "other48", "market16"):
                out["checks"][k] = passes(z)
        out["recent_misses"] = [
            {
                "origin": w["origin"],
                "city": k,
                "report": w["reports"].get(PROVINCE.get(k), {"state": "outside"}),
            }
            for w in tape[-70:]
            for k in g["groups"]["primary"]
            if w["cities"][k]["bull"] and w["cities"][k]["observed_sign"] < 0
        ]
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_provincesave"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, province_first_taken=first)
    return final


if __name__ == "__main__":
    run(build)
