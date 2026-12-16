"""Assess conversion and FX balance pressure at the original issue clocks."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_banktrade import scope
from .city_resale_fxbook import audit, replay
from .run_city_credit import CREDIT_SHA
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_fxbook_source import PROTOCOL, PROTOCOL_SHA
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bandlag-20261215-v1.json"
PARENT_SHA = "ba74c505f1b8fddb171943e8e9e9d48be376b9e0a1b8d87acfe66addc6a0ede6"
SOURCE = "city-resale-fxbook-source-20261215-v1.json"
SOURCE_SHA = "1868dc9d2b105c8119812d52f546648f1de742e6d89449203972564b13653e20"


def inputs(doc):
    source = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    if (
        source["parent_sha256"] != CREDIT_SHA
        or source["protocol_sha256"] != PROTOCOL_SHA
        or source["historical_vintage_verified"]
    ):
        raise ValueError("different PBC source")
    for name, digest in (
        ("run_city_resale_fxbook_source", source["script_sha256"]),
        ("city_resale_fxbook", source["model_sha256"]),
    ):
        path = f"scripts/analysis/{name}.py"
        _verified(ROOT / path, digest)
        doc["code_sha256"][path] = digest
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["fxbook_available_at"] = source["input_available_at"]
    return {date.fromisoformat(k + "-01"): v for k, v in source["series"].items()}


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    book = inputs(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], book)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members, "PABCD")
            info = audit(seq, members)
            out["audit"][k] = info
            if k in REQUIRED:
                scores = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and info["first"]["net"] > 0
                    and all(scores["P"]["hits"] > scores[a]["hits"] for a in "AB")
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_fxbook"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False)
    return final


if __name__ == "__main__":
    run(build)
