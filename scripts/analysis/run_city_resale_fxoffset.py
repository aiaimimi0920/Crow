"""Was the foreign-currency movement offset by domestic household borrowing?"""

from .city_fold_harness import run
from .city_resale_fxbook import replay as external
from .city_resale_fxoffset import audit, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_fxbook import inputs
from .run_city_resale_loanslice import load
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fxbook-20261215-v1.json"
PARENT_SHA = "d739800e3a1ab928f2dcbd181acba2127cfaad52b88922871cb673c59827e69c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FXOFFSET_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f2ea01139f0d3e1620a96b0fd743cb45ee2fd5e168562cbab9f7a46643db1b59"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    book = inputs(doc)
    streams, stamp = load(doc)
    if stamp != doc["loanslice_available_at"]:
        raise ValueError("different loan extraction time")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        prior = external(g, cal, {"initial": 2, "revision": 1}[stage], book)
        if prior != g["windows"]:
            raise ValueError("different currency replay")
        tape = replay(prior, streams)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            info = audit(seq, members)
            out["audit"][k] = info
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and info["retained"]["net"] > 0
                    and info["retained_error_sum_delta"] <= 0
                    and all(scores["P"]["hits"] > scores[a]["hits"] for a in "CD")
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fxoffset"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
