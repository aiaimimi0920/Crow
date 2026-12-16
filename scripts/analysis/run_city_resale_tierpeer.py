"""Replay matched peer decisions without opening additional targets."""

from .city_fold_harness import run
from .city_resale_tierpeer import audit, overlap, replay
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_tierflow import load
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-tierflow-20261215-v1.json"
PARENT_SHA = "95f08069950b6be243f7f6d2c830937b28e1dab5f52d5195e7cda7bb14c40204"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TIERPEER_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a1601f1dd56eabbca0190304e0938a9f912cfe192c1f2bb5f60bc0afe0f5b769"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    data = load(doc)
    if data["extracted_at"] != doc["tierflow_available_at"]:
        raise ValueError("different tier clock")
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], data)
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
            stats = out["audit"][k] = audit(seq, members)
            counts = stats["counts"]
            for arm in "PABCD":
                p = z["all"]["pairs"][arm + "-J"]
                if (p["gained"], p["lost"]) != (
                    counts[arm + "_saved"],
                    counts[arm + "_lost"],
                ):
                    raise ValueError("different action totals")
            if k in REQUIRED:
                other = stats["null"]["max_other"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(counts["P"] > counts[a] for a in "ABCD")
                    and audit(seq[-58:], members)["counts"]["P"] > 0
                    and (
                        k != "joint"
                        or (
                            counts["P_outside"] > 0
                            and counts["P_without_example"] > 0
                            and other is not None
                            and counts["P"] > other
                        )
                    )
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_tierpeer"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        price_month_overlap={
            k: overlap(
                *(results[s]["audit"][k]["ledger"] for s in ("initial", "revision"))
            )
            for k in REQUIRED
        },
    )
    return final


if __name__ == "__main__":
    run(build)
