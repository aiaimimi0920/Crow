"""Out-of-time amplitude and direction checks on unmodified forecast coverage."""

from . import city_resale_driftshrink as model
from .city_fold_harness import run
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-citydrift-20261216-v1.json"
PARENT_SHA = "32828c2ce445e4f39d9c7fe4300978795f77aaac631ee70c5b57ff9b1083bb20"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DRIFTSHRINK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1ce313d2fdce4cc02038a12ce3378f1bcba54e21667c6e990ad5a19740c2542f"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        tape = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[stage],
            doc["publication_proxy"][stage],
        )
        z = results[stage] = {
            "checks": {"independent": False},
            "results": {},
            "corrections": {
                r["origin"]: [r["center"], r["moves"]]
                for r in tape
                if r["center"] is not None
            },
        }
        for name in ("primary", "other48", "market16"):
            q = z["results"][name] = model.audit(
                tape if name == "primary" else tape[19:], g["groups"][name], cal
            )
            if q["all"]["scores"]["A"] != g["results"][name]["all"]["scores"]["A"]:
                raise ValueError("baseline changed")
            z["checks"][name] = q["gates"]["P"]
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_driftshrink"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
