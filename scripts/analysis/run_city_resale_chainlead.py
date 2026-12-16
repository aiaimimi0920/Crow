"""Paired six-month replay with predeclared construction and appliance votes."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_chainlead import audit, replay
from .city_resale_chainlead_source import load
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mortgagegap-20261215-v1.json"
PARENT_SHA = "1ec44a257c0f4544d12f99e527d672ec58188659e54713b6c1dc4e020eff998a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CHAINLEAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "05062d7a0b85e443c11157786077a6679bad5180352238c4aba84636b4db7631"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    source = "scripts/analysis/city_resale_chainlead_source.py"
    doc["code_sha256"][source] = sha256((ROOT / source).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    days, prices, suspect, coverage, first = load(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        if any(w["issued_on"] >= str(first) for w in g["windows"]):
            raise ValueError("review actual quote coverage")
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], days, prices)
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
            stats = out["audit"][k] = audit(seq, members, suspect)
            votes = stats["votes"]
            if votes["all"]["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("inconsistent action ledger")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AB")
                    and votes["other_targets"]["net"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_chainlead"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True, quote_check=coverage)
    return final


if __name__ == "__main__":
    run(build)
