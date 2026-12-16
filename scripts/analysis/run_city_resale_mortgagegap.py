"""Published mortgage rates and five/ten year government yields for wide rallies."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_bond_source as bond
from .city_fold_harness import run
from .city_resale_mortgagecost import register
from .city_resale_mortgagegap import audit, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_carrycross import RATES
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankrotation-20261215-v1.json"
PARENT_SHA = "2b01c7fc8c6c5973590f3a71d39300a68ff710d8495ec1a272f58fd9b31760f2"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MORTGAGEGAP_PROTOCOL_20261215.md"
PROTOCOL_SHA = "2c7f648bba8a638a5755d276a07d7fc7c0325cb3679ba2fd14bbca0696d28341"
SOURCE = "city-bond-source-20261213-v1.json"
SOURCE_SHA = "aef2fd6cd4abfd8ddbb79ff5e31d59b42665e0f0e842196a68b707884836e1e1"


def inputs(doc):
    src = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    if (
        src["terms"] != list(bond.HEADERS[1:])
        or src["unit"] != "bp"
        or src["curve_sha256"] != bond.CURVE_SHA
        or src["protocol_sha256"] != bond.PROTOCOL_SHA
        or src["historical_vintage_verified"] is not False
    ):
        raise ValueError("unexpected bond source")
    _verified(bond.PROTOCOL, bond.PROTOCOL_SHA)
    doc["sources"][bond.PROTOCOL.relative_to(ROOT).as_posix()] = bond.PROTOCOL_SHA
    doc["inputs"][SOURCE] = SOURCE_SHA
    for name, digest in src["code_sha256"].items():
        _verified(ROOT / name, digest)
        doc["code_sha256"][name] = digest
    rates = register(_verified(ROOT / RATES, doc["sources"][RATES]))
    doc["mortgage_available_at"] = max(v["retrieved"] for v in rates.values())
    doc["treasury_available_at"] = src["input_available_at"]
    return rates, {date.fromisoformat(d): v for d, v in src["rates"].items()}


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    rates, curve = inputs(doc)
    first = min(doc["mortgage_available_at"], doc["treasury_available_at"])
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        if any(w["issued_on"] >= first[:10] for w in g["windows"]):
            raise ValueError("review source retrieval clock")
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], rates, curve)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "audit": {},
            "checks": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            stats = out["audit"][k] = audit(seq, members)
            if stats["counts"]["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("inconsistent action ledger")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AB")
                    and stats["counts"]["outside"] > 0
                    and stats["drop"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mortgagegap"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
