"""Replay broad stalls with a strictly prior CNI relative-price signal."""

from .city_fold_harness import run
from .city_resale_bankrotation import audit, replay
from .city_resale_banktrade_source import market
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-breadthsingle-20261215-v3.json"
PARENT_SHA = "6b05c5d00aad17274fc76d5ea996c7e0d1a311c4b933cd57b4ebb4eee0d6635d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKROTATION_PROTOCOL_20261215.md"
PROTOCOL_SHA = "0a2cbe391fe9b7e81eea84c1994ac4c25cb3a608f30a78d8f091cf88768767ce"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    dates, data, inputs, taken = market()
    if (
        any(doc["inputs"][k] != v for k, v in inputs.items())
        or taken != doc["banktrade_available_at"]
    ):
        raise ValueError("different source")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        if any(w["issued_on"] >= taken[:10] for w in g["windows"]):
            raise ValueError("review actual quote coverage")
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], dates, data)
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
            totals = stats["totals"]
            if any(
                totals["all"]["arms"][a] != z["all"]["pairs"][a + "-J"]["net"]
                for a in "PABCD"
            ):
                raise ValueError("different action gains")
            if k in REQUIRED:
                s = z["all"]["scores"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(s["P"]["hits"] > s[a]["hits"] for a in "AB")
                    and all(
                        totals.get(t, {}).get("arms", {}).get("P", 0) > 0
                        for t in ("other_prices", "other_targets")
                    )
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankrotation"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, post_hoc=True)
    return final


if __name__ == "__main__":
    run(build)
