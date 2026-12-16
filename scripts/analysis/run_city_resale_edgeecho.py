"""Use only earlier revisions; score overlap separately after generating all calls."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_edgeecho as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_dissenttwin import PARENT as PANEL
from .run_city_resale_drainpair import check
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-edgescale-20261216-v1.json"
PARENT_SHA = "873258336611f47487283c737bd341a3d172d95e61fe93c213e17b3a32a7771c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDGEECHO_PROTOCOL_20261216.md"
PROTOCOL_SHA = "8b42070199282d7f8006526eb33eb9f2a491b393aca722a10224979ae1827a9b"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = json.loads(_verified(OUTPUT_ROOT / PANEL, doc["inputs"][PANEL]))[
        "publication_proxy"
    ]
    results = {}
    for s in ("initial", "revision"):
        g = panel[s]
        tape = model.replay(panel, cal, s)
        out = results[s] = {
            "groups": g["groups"],
            "results": {},
            "audit": {},
            "checks": {"independent": False},
        }
        for k, keys in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            prior = g["results"][k]
            z = out["results"][k] = report(seq, keys, prior)
            scale = doc["publication_proxy"][s]["audit"][k] if s == "initial" else None
            audit = out["audit"][k] = model.study(seq, keys, cal, scale)
            ok = check(z, prior, audit)
            if k in REQUIRED:
                p = audit["outside"]["P"]
                out["checks"][k] = (
                    ok
                    and passes(z, "P")
                    and p["delta"] <= 0
                    and min(p[x] for x in ("net", "adverse", "spaced", "drop_year")) > 0
                )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edgeecho"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
