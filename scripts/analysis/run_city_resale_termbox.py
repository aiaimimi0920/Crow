"""Bound what any uniform decision on the three signs can achieve."""

from collections import Counter

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_termbox import ARMS, enumerate_tables, partition, replay
from .city_reversal_metrics import paired
from .run_city_resale_bandyear import passes as gate
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed, stress
from .run_city_resale_termsplit import calendars
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_twincycle import combine

PARENT = "city-resale-zjvintage-20261215-v1.json"
PARENT_SHA = "c2ef00085fee40859b5c2cea866470f485937e3451c7b3c701425f1170dc6c79"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TERMBOX_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b65cdc02a8a2e5ba12d1451443622cf64860f27325149a806484b286e94d1b63"


def summary(seq):
    cs = [c for w in seq for c in w["cities"].values()]
    cells, upper = partition(seq)
    return {
        "n": len(cs),
        "months": len(seq),
        "cells": cells,
        "report_ceiling": upper,
        "bull": sum(c["bull"] for c in cs),
        "available": sum(bool(c["cell"]) for c in cs),
        "scores": {a: scores(cs, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in cs if changed(c, a)], a, "L") for a in ARMS},
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {"all": summary(seq), "recent": summary(seq[-70:]), "stress": stress(seq)}
    for tag in ("all", "recent"):
        a = z[tag]
        if any(a["scores"][arm] != prior[tag]["scores"][arm] for arm in "NL"):
            raise ValueError("different benchmark")
        if a["cells"].get("-+-", [0, 0])[:2] != [
            a["moves"]["P"][key] for key in ("n", "net")
        ]:
            raise ValueError("wrong cell")
    releases: Counter[str] = Counter()
    for w in seq:
        for c in w["cities"].values():
            if changed(c, "P"):
                releases[w["terms"]["month"]] -= c["observed_sign"]
    z["stress"].update(
        by_report=dict(releases),
        without_report=releases.total() - max([0, *releases.values()]),
    )
    return z


def passes(z):
    v = z["all"]["moves"]
    return (
        gate(z, False)
        and all(v["P"]["net"] > v[a]["net"] for a in "DSTB")
        and all(z["stress"][k] > 0 for k in ("spaced", "two_months", "without_report"))
    )


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("unexpected actual windows")
    cal, _ = sources(doc, books)
    prices, _ = combine(doc, books, cal)
    pair, actual, facts = calendars()
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(
            g["windows"], cal, prices, pair, actual, {"initial": 2, "revision": 1}[s]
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
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_termbox"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        terms_extracted=facts["input_available_at"],
        hindsight=enumerate_tables(results),
    )
    return final


if __name__ == "__main__":
    run(build)
