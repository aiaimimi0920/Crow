"""Test city selection without reusing the current signal in the ranking."""

from . import city_resale_gtvhabit as model
from .city_fold_harness import run
from .city_resale_gtvstreak import earliest
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-gtvstreak-20261216-v1.json"
PARENT_SHA = "271537e35ddb1e3dc359fbbec8789cfeccc5c31d6f343e090a0e87b9586a83fa"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GTVHABIT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "95c52699ad30fbbfe5e3bdd36069399505e5d47564b117eb93d85ed822040644"


def study(g, cal, stage, rows, n):
    tape = model.replay(g, cal, stage, rows, n)
    z = score(g, tape, cal)
    for k, r in z["signal"].items():
        seq = tape if k == "primary" else tape[19:]
        r["selection"] = model.selection(
            z["audit"][k]["ledger"], [w["origin"] for w in seq]
        )
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        rows = doc["publication_proxy"][stage]["rows"]
        z = results[stage] = study(g, cal, stage, rows, 12)
        z["long"] = study(g, cal, stage, rows, 20)
        z["checks"]["new_period"] = False
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gtvhabit"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    out["earliest"] = {
        label: {k: earliest(data, k) for k in ("primary", "other48", "market16")}
        for label, data in (
            ("base", results),
            ("long", {s: z["long"] for s, z in results.items()}),
        )
    }
    return out


if __name__ == "__main__":
    run(build)
