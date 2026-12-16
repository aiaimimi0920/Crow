"""Compare decisions on the same publication, by first and last divergent layer."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_origintrace as model
from .city_fold_harness import run
from .city_resale_callpair import LEDGER
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_dissenttwin import PARENT as PANEL
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_localbreak import BRIDGE
from .run_city_resale_lowecho import BASE, EVENTS
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-edgeecho-20261216-v1.json"
PARENT_SHA = "cc707b091f0b1cc9b05376b0de412afd892e3467f0de3adedca4c98ecb682629"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ORIGINTRACE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "7577210caa5b13bc10aa038775bf3e2875cc85323d380eaa71516ce9168de706"
ZONE = "city-resale-jointguard-20261214-v1.json"


def read(doc, name):
    return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
        "publication_proxy"
    ]


def inputs(doc):
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    panel = read(doc, PANEL)
    layers = [read(doc, f) for f in (LEDGER, BRIDGE, ZONE, EVENTS, BASE)]
    indices = {}
    hits = {}
    for s in ("initial", "revision"):
        indices[s] = {}
        hits[s] = {}
        for name in ("joint", "market16"):
            paths, hits[s][name] = model.paths(panel[s], name, s, layers)
            if indices[s].keys() & paths.keys():
                raise ValueError("overlapping groups")
            indices[s].update(paths)
    return panel, indices, hits


def evaluate(g, tape, cal, algorithm):
    out = {
        "groups": g["groups"],
        "results": {},
        "audit": {},
        "checks": {"independent": False},
    }
    for k, keys in g["groups"].items():
        seq = tape if k == "primary" else tape[19:]
        prior = g["results"][k]
        z = out["results"][k] = report(seq, keys, prior)
        audit = out["audit"][k] = algorithm.audit(seq, keys, cal)
        ok = check(z, prior, audit)
        if k in REQUIRED:
            p = audit["outside"]["P"]
            out["checks"][k] = (
                ok
                and passes(z, "P")
                and p["delta"] <= 0
                and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
            )
    return out


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, indices, hits = inputs(doc)
    results = {}
    for s, g in panel.items():
        tape = model.replay(panel, cal, s, indices)
        z = results[s] = evaluate(g, tape, cal, model)
        z["stage_hits"] = hits[s]
        for k, audit in z["audit"].items():
            old = doc["publication_proxy"][s]["audit"][k]["ledger"]
            expected = {
                (r["origin"], r["city"]): r["net"] for r in old if r["first"] == "L"
            }
            if expected != {
                (r["origin"], r["city"]): r["net"] for r in audit["ledger"]
            }:
                raise ValueError("different same-table candidates")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_origintrace"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
