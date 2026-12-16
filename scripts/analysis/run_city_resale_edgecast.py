"""Audit early switches, then test cross-cohort transfer on untouched calls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_edgecast as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_dissenttwin import PARENT, PARENT_SHA, TWIN
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDGECAST_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3cdfb16011e05adf98f41bb77e8942c9961b9bcf1a8ddec12223bd3635e3de3c"
STUDY = "city-resale-dissenttwin-20261216-v1.json"
STUDY_SHA = "65482c1879752fd561d864fd7c7c3da266e451254749f898746a11651cf4d2b0"


def evaluate(g, tape, cal):
    results, audits, checks = {}, {}, {"independent": False}
    for k, members in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = results[k] = report(seq, members, prior)
        audit = audits[k] = model.study(seq, members, cal)
        ok = check(z, prior, audit)
        if k in REQUIRED:
            p = audit["outside"]["P"]
            checks[k] = (
                ok
                and passes(z, "P")
                and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
                and p["delta"] <= 0
            )
    return {
        "groups": g["groups"],
        "results": results,
        "audit": audits,
        "checks": checks,
    }


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    ref = json.loads(_verified(OUTPUT_ROOT / STUDY, STUDY_SHA))
    doc["inputs"][STUDY] = STUDY_SHA
    twin = json.loads(_verified(OUTPUT_ROOT / TWIN, doc["inputs"][TWIN]))
    results = {}
    for s, lag in (("initial", 2), ("revision", 1)):
        g = doc["publication_proxy"][s]
        tape, pairs = model.replay(g, twin["publication_proxy"][s], lag, cal)
        z = results[s] = evaluate(g, tape, cal)
        path = z["path"] = model.trace(proxy, markets, s, g, pairs)
        old = ref["publication_proxy"][s]["results"]["joint"]["clean"]
        if (
            path["n"] != old["early"]
            or [sum(x) for x in zip(*path["last"].values(), strict=True)]
            != old["parts"]["T"]
            or any(
                path["levels"][a] != [old[b]["moves"], old[b]["net"]]
                for a, b in (("S", "T"), ("L", "L"))
            )
        ):
            raise ValueError("unmatched earlier study")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edgecast"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
