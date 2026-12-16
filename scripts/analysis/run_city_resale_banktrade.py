"""Evaluate the two sectors jointly and against the matched one-sector controls."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_banktrade import replay, scope, stronger
from .city_resale_banktrade_source import market
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-yearrank-20261215-v1.json"
PARENT_SHA = "5eb5169f565f1d73b37909cc0330caf7afa3b078ec21628973d4586068bfc674"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKTRADE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "cbe12b9ace2b8e2eff1131f33ca37606c027179c1d638082f423f3304824caf3"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    dates, data, inputs, taken = market()
    doc["inputs"].update(inputs)
    f = "scripts/analysis/city_resale_banktrade_source.py"
    doc["code_sha256"][f] = sha256((ROOT / f).read_bytes()).hexdigest()
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], dates, data)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and stronger(z)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_banktrade"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, banktrade_available_at=taken)
    return final


if __name__ == "__main__":
    run(build)
