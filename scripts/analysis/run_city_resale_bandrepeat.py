"""Does persistence help outside the discovery cities and shared price episodes?"""

import json
from collections import Counter
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_bandrepeat import ARMS, replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_banderosion import exposure
from .run_city_resale_bandyear import FACTS
from .run_city_resale_bandyear import passes as score_gate
from .run_city_resale_giveback import changed, equal_slots, stress
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-banderosion-20261215-v1.json"
PARENT_SHA = "3a372644c0feb61cb7509ab231e48728566f79734e1c81d70274463c96179347"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDREPEAT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "46cc322b9c515b7cfa32af00a478405108a4bfbe3c7c81cbf3748c8631f65894"


def runs(seq):
    counts: dict[str, Counter] = {}
    for k in seq[0]["cities"]:
        buf = []
        for w in seq:
            c = w["cities"][k]
            if c["streak"]:
                buf.append(c["observed_sign"])
                if len(buf) != c["streak"]:
                    raise ValueError("incomplete alert episode")
                continue
            if buf:
                tally(counts, buf)
                buf = []
        if buf:
            tally(counts, buf)
    return counts


def tally(counts, buf):
    row = counts.setdefault(str(len(buf)), Counter())
    row["episodes"] += 1
    for i, truth in enumerate(buf):
        phase = ("first", "second", "later")[min(i, 2)]
        row[phase + {-1: "_gain", 1: "_loss", 0: "_flat"}[truth]] += 1


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    moves = {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS}
    for all_, x, y in ("IOP", "PST"):
        if any(
            moves[all_][k] != moves[x][k] + moves[y][k]
            for k in ("n", "gained", "lost", "net")
        ):
            raise ValueError("alert partition drift")
    return {
        "n": len(cs),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": moves,
        "equal_expected_net": fsum(map(equal_slots, seq)),
    }


def report(seq, members, prior):
    rows = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in seq]
    z = {
        "all": summary(rows),
        "recent": summary(rows[-70:]),
        "runs": runs(rows),
        "stress": {**stress(rows), **exposure(rows)},
    }
    if prior:
        for tag in ("all", "recent"):
            for a, b in zip("NLI", "NLP", strict=True):
                if z[tag]["scores"][a] != prior[tag]["scores"][b]:
                    raise ValueError("different benchmarks")
    return z


def passes(z, independent):
    if not score_gate(z, False):
        return False
    moves = z["all"]["moves"]
    return not independent or (
        moves["P"]["net"]
        > max(z["all"]["equal_expected_net"], *(moves[a]["net"] for a in ARMS[1:]))
        and all(z["stress"][k] > 0 for k in ("spaced", "two_months", "without_release"))
    )


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    facts = json.loads(_verified(OUTPUT_ROOT / FACTS, doc["inputs"][FACTS]))
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        if (
            max(w["issued_on"] for w in g["windows"])
            >= facts["input_available_at"][:10]
        ):
            raise ValueError("actual time overlap")
        tape = replay(g["windows"], facts["sources"])
        groups = g["groups"].copy()
        groups["other48"] = sorted(set(groups["joint"]) - set(groups["primary"]))
        if len(groups["other48"]) != 48 or set(groups["joint"]) & set(
            groups["market16"]
        ):
            raise ValueError("invalid validation groups")
        out = results[s] = {
            "windows": tape,
            "groups": groups,
            "results": {},
            "checks": {},
        }
        for k, prior in {**g["results"], "other48": None}.items():
            z = report(tape if k == "primary" else tape[19:], groups[k], prior)
            out["results"][k] = z
            out["checks"][k] = passes(z, k in ("other48", "market16"))
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bandrepeat"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        bands_available_at=doc["bands_available_at"],
    )
    return final


if __name__ == "__main__":
    run(build)
