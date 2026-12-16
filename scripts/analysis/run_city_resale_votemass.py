"""Compare count and amplitude divergence across three historical panels."""

import json
from math import fsum

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import error, hit, scores
from .city_fold_harness import run
from .city_paired_study import intervals
from .city_resale_leadgap import calendars
from .city_resale_votemass import ARMS, SOURCES, replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_giveback import changed
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votesize import passes, pressure

PARENT = "city-resale-rallyguard-20261215-v1.json"
PARENT_SHA = "91ebe09f249d0f251c5fdacb81af5fe68564a0c7f92548ec5ada6a1ae70c8d2e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VOTEMASS_PROTOCOL_20261215.md"
PROTOCOL_SHA = "9002a5de96835abf770890cdf042e5ed36249ddd2af3f7b9ee01e553b5f32d4f"
TWIN = "city-resale-votetwin-20261215-v1.json"
KNOWN = ("2014", "2021", "2023")


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    outside = [
        c for w in seq if w["origin"][:4] not in KNOWN for c in w["cities"].values()
    ]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "outside": {
            a: paired([c for c in outside if changed(c, a)], a, "L") for a in ARMS
        },
        "exclusive": {
            a: paired([c for c in rows if changed(c, a) and not changed(c, b)], a, "L")
            for a, b in ("PJ", "JP")
        },
    }


def month_delta(w, a):
    rows = w["cities"].values()
    return [
        sum(int(hit(c, a)) - int(hit(c, "L")) for c in rows),
        fsum(error(c, a) - error(c, "L") for c in rows),
    ]


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {a: pressure(seq, a) for a in "PJD"},
    }
    z["stress"] = z["pressure"]["P"]
    z["intervals"] = intervals(
        tuple(w["origin"] for w in seq),
        {a: np.array([month_delta(w, a) for w in seq]) for a in "PJD"},
        z["all"]["n"],
    )
    for tag in ("all", "recent"):
        a = z[tag]
        if (
            any(a["scores"][k] != prior[tag]["scores"][k] for k in "NL")
            or a["scores"]["J"] != prior[tag]["scores"]["P"]
        ):
            raise ValueError("different scores")
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    pairs = calendars(doc, books)
    original = json.loads(_verified(OUTPUT_ROOT / TWIN, doc["inputs"][TWIN]))[
        "publication_proxy"
    ]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        extra = {tag: sorted(proxy[tag][s]["windows"][-1]["cities"]) for tag in SOURCES}
        voters = [k for names in extra.values() for k in names]
        if sorted(voters) != sorted(g["groups"]["donors"]):
            raise ValueError("different donor groups")
        tape = replay(
            g,
            original[s]["windows"],
            markets["market52"]["primary"][s]["windows"],
            pairs,
            {**g["groups"], **extra},
        )
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "voters": extra,
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                for a in "PD":
                    out["checks"][k + "_" + a] = (
                        passes(z, a) and z["all"]["outside"][a]["net"] > 0
                    )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_votemass"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
