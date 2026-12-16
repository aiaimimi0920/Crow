"""Evaluate the marginal contribution of corroboration beyond the original alarm."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_direction_metrics import scores
from .city_fold_harness import run
from .city_resale_blocdrift import ARMS, replay
from .city_resale_earlybloc import diff_rows
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_resale_earlybloc import PARENT as MASS
from .run_city_resale_earlybloc import eligible
from .run_city_resale_flatfill import sources
from .run_city_resale_giveback import changed
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_votesize import pressure

PARENT = "city-resale-earlybloc-20261215-v1.json"
PARENT_SHA = "12865640ad64bbb2c63692d27a7b4f7177d60aff2c94447190eaa69411e56a2b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BLOCDRIFT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f3823634b5e0ab7a298ba737d9629fe5fb1438d529a75e5df0992f1e43363da3"


def summary(seq):
    rows = [c for w in seq for c in w["cities"].values()]
    return {
        "n": len(rows),
        "months": len(seq),
        "scores": {a: scores(rows, a) for a in "NL" + ARMS},
        "moves": {a: paired([c for c in rows if changed(c, a)], a, "L") for a in ARMS},
        "added": {
            a: paired(
                [c for c in rows if c["forecast_sign"][a] != c["forecast_sign"]["J"]],
                a,
                "J",
            )
            for a in ARMS
        },
        "over_J": {a: paired(rows, a, "J") for a in ARMS},
        "removed": {
            year: paired(
                [
                    c
                    for w in seq
                    if not w["origin"].startswith(year)
                    for c in w["cities"].values()
                ],
                "P",
                "J",
            )
            for year in ("2014", "2015")
        },
    }


def report(tape, members, prior):
    seq = [{**w, "cities": {k: w["cities"][k] for k in members}} for w in tape]
    z = {
        "all": summary(seq),
        "recent": summary(seq[-70:]),
        "pressure": {"P": pressure(seq, "P"), "extra": pressure(diff_rows(seq), "P")},
    }
    z["stress"] = z["pressure"]["P"]
    for tag in ("all", "recent"):
        a = z[tag]
        if (
            any(a["scores"][k] != prior[tag]["scores"][k] for k in "NLJ")
            or a["scores"]["A"] != prior[tag]["scores"]["P"]
        ):
            raise ValueError("different anchors")
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    mass = json.loads(_verified(OUTPUT_ROOT / MASS, doc["inputs"][MASS]))[
        "publication_proxy"
    ]
    results: dict[str, dict] = {}
    for s, g in doc["publication_proxy"].items():
        tape = replay(g, mass[s], cal, {"initial": 2, "revision": 1}[s])
        out = results[s] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            if k in REQUIRED:
                out["checks"][k] = eligible(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_blocdrift"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
