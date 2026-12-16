"""Same-origin test of a weak balance-to-income signal during local rebounds."""

import json
from collections import Counter
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_mortstock import ARMS, replay
from .city_resale_mortstock_source import TABLE, income, series
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, equal_slots, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-paystress-20261215-v1.json"
PARENT_SHA = "0c78ff0953fe3082bffcd5aa26d4e15bc9d7aa14d9456d7121e28c7490bff1ab"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MORTSTOCK_PROTOCOL_20261215.md"
PROTOCOL_SHA = "55f3c2fdf5a4e58a599bd85b2edc5e1a15ededea452da30607b5d766d0149f1a"
TABLE_SHA = "c83d4aab198d2f4f239b3b6b05b614863ed41861480e0198421abcfed19445ba"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(cs),
        "months": len(seq),
        "usable": sum(bool(w["report"]) for w in seq),
        "relaxed": sum(bool(w["relaxed"]) for w in seq),
        "weak": sum(bool(w["report"] and w["report"]["weak"]) for w in seq),
        "eligible": sum(c["eligible"] for c in cs),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def exposure(seq):
    ledger: dict[str, Counter] = {}
    for w in seq:
        if not w["report"]:
            continue
        r = w["report"]
        row = ledger.setdefault(r["quarter"], Counter())
        row["months"] += 1
        row["weak_months"] += int(r["weak"])
        for c in w["cities"].values():
            if c["eligible"]:
                row["bullish"] += 1
                row["missed"] += int(c["observed_sign"] < 0)
                row["annual_down"] += int(c["annual_down"])
            if changed(c, "P"):
                row["moves"] += 1
                row["net"] -= c["observed_sign"]
    gains = [r["net"] for r in ledger.values()]
    return {"ledger": ledger, "without_report": sum(gains) - max([0, *gains])}


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "stress": stress(seq),
        "release": exposure(seq),
    }
    for tag in ("all", "recent"):
        for a in "NL":
            if z[tag]["scores"][a] != prior[tag]["scores"][a]:
                raise ValueError("benchmark drift")
    return z


def passes(z, main):
    for tag in ("all", "recent"):
        f = z[tag]["scores"]
        if any(
            f["P"]["hits"] <= f[a]["hits"]
            or f["P"]["mae_pp"] > f[a]["mae_pp"]
            or f["P"]["directional_n"] < f[a]["directional_n"]
            for a in "NL"
        ):
            return False
    if not main:
        return True
    stats = z["all"]
    moves = stats["moves"]
    return (
        moves["P"]["net"]
        > max(stats["equal_expected_net"], *(moves[a]["net"] for a in "WAZ"))
        and z["release"]["without_report"] > 0
        and sum(v > 0 for v in z["stress"]["by_year"].values()) >= 2
        and all(
            z["stress"][k] > 0
            for k in ("spaced", "two_months", "without_bj", "without_last_five")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    path = "scripts/analysis/city_resale_mortstock_source.py"
    doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    data = series(json.loads(_verified(TABLE, TABLE_SHA)), income())
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g["windows"], cal, {"initial": 2, "revision": 1}[stage], data)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, prior in g["results"].items():
            z = report(tape if k == "primary" else tape[19:], g["groups"][k], prior)
            out["results"][k] = z
            out["checks"][k] = passes(z, k == "joint")
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mortstock"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        balances={str(d): v for d, v in data.items()},
        actual_usable=0,
    )
    return final


if __name__ == "__main__":
    run(build)
