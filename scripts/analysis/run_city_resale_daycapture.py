"""Replay daily sector capture and test feasibility of filtering each signal."""

from .city_equity_source import load
from .city_fold_harness import run
from .city_resale_daycapture import replay, scope
from .run_city_equity import BUNDLE
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-historyfloor-20261215-v1.json"
PARENT_SHA = "32a420dc737fcefe1c3cceec35fd2df9c627e91e0ba81045944e15a424773b8c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DAYCAPTURE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b6a545499d1f5655bfcace6f7f1025910081ccfee467ca7791dc1f006e79f4b5"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    quotes, index = load(BUNDLE)
    for name, row in index.items():
        doc["inputs"][BUNDLE.name + "/" + name] = row["sha256"]
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], quotes)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["scope"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            arm = scope(tape if k == "primary" else tape[19:], members)
            out["scope"][k] = arm
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and not arm["P"]["conflicts"]
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_daycapture"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, equity_taken_day=str(quotes.taken))
    return final


if __name__ == "__main__":
    run(build)
