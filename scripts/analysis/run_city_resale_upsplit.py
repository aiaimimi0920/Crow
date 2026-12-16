"""Run the cross-cohort two-part rebound study against the fixed J calls."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_upsplit import replay
from .city_resale_upsplit_audit import diagnostics
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-annualload-20261215-v1.json"
PARENT_SHA = "e6bc6e19c536bece6d1f047dd0e978ed3ae67337918cc2fcded4c2c4b4915f6b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_UPSPLIT_PROTOCOL_20261215.md"
PROTOCOL_SHA = "5806ad9e01bcc2696413dc0b3fdeb061d8e479fff714855bd4c90fa7ceb63868"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    audit = "scripts/analysis/city_resale_upsplit_audit.py"
    doc["code_sha256"][audit] = sha256((ROOT / audit).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage])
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
            stats = out["audit"][k] = {
                "all": diagnostics(seq, members),
                "last58": diagnostics(seq[-58:], members),
            }
            if stats["all"]["counts"]["net"] != z["all"]["pairs"]["P-J"]["net"]:
                raise ValueError("different rebound switches")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AB")
                    and stats["last58"]["counts"]["net"] > 0
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_upsplit"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
