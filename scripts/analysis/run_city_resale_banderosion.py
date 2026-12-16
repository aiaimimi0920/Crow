"""Full-panel paired test, with leave-one-report and common-target diagnostics."""

import json
from collections import Counter
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_banderosion import ARMS, replay
from .city_resale_leadgap import calendars
from .city_resale_misscover import cover
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_bandyear import FACTS
from .run_city_resale_bandyear import passes as score_gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, equal_slots, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandyear-20261215-v1.json"
PARENT_SHA = "dadb18f16e48bb94553bfc86ae4f131593d920381fa18079216a9950ba67e8d9"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDEROSION_PROTOCOL_20261215.md"
PROTOCOL_SHA = "c487523f8dd286d156d5b5fe45138e9bbe2e70b7ad6d9623b343896d8e8e3dde"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    eligible = [c for c in cs if c["eligible"]]
    return {
        "n": len(cs),
        "complete": sum(c["complete"] for c in cs),
        "bullish": sum(c["complete"] and c["forecast_sign"]["L"] > 0 for c in cs),
        "eligible": len(eligible),
        "missed": sum(c["observed_sign"] < 0 for c in eligible),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def exposure(seq):
    affected: Counter[str] = Counter()
    gains: Counter[str] = Counter()
    outside = 0
    net = 0
    for w in seq:
        for k, c in w["cities"].items():
            if not changed(c, "P"):
                continue
            gain = -c["observed_sign"]
            net += gain
            for m in w["reports"]:
                affected[m] += gain
            if k not in ("北京", "深圳"):
                outside += gain
            if gain > 0:
                gains[w["origin"]] += 1
    return {
        "without_pair": outside,
        "by_release": dict(affected),
        "without_release": net - max([0, *affected.values()]),
        "gains": cover(gains),
    }


def report(seq, members, prior):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {
        "all": summary(rows),
        "recent": summary(rows[-70:]),
        "stress": {**stress(rows), **exposure(rows)},
    }
    for tag in ("all", "recent"):
        if any(z[tag]["scores"][a] != prior[tag]["scores"][a] for a in "NL"):
            raise ValueError("different baseline scores")
    return z


def passes(z, main):
    if not score_gate(z, False):
        return False
    moves = z["all"]["moves"]
    return not main or (
        moves["P"]["net"]
        > max(z["all"]["equal_expected_net"], *(moves[a]["net"] for a in ARMS[1:]))
        and all(
            z["stress"][k] > 0
            for k in ("without_pair", "spaced", "two_months", "without_release")
        )
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("check actual retrieval")
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))
    cal, _ = sources(doc, books)
    pairs = calendars(doc, books)
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if (
            max(w["issued_on"] for w in g["windows"])
            >= facts["input_available_at"][:10]
        ):
            raise ValueError("review actual windows")
        tape = replay(
            g["windows"], cal, {"initial": 2, "revision": 1}[s], facts["sources"], pairs
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, prior in g["results"].items():
            z = report(tape if k == "primary" else tape[19:], g["groups"][k], prior)
            out["results"][k] = z
            out["checks"][k] = passes(z, k == "joint")
    result = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_banderosion"
    )
    result.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        bands_available_at=doc["bands_available_at"],
    )
    return result


if __name__ == "__main__":
    run(build)
