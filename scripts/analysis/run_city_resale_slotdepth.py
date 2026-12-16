"""Keep directional decisions frozen while quantifying the effect of shortlist size."""

from .city_fold_harness import run
from .city_resale_slotdepth import diagnose
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-oneslot-20261215-v1.json"
PARENT_SHA = "56945688e45df4dca205711704dc6d6f367580200bb02b2e0e61ed7bcc14d04d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SLOTDEPTH_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f19e2347e2c1dc086e2c0e17b599b00a9067f39f8272ec239d31247c784b0b96"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    results = doc["publication_proxy"]
    diagnostics = {s: diagnose(g) for s, g in results.items()}
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_slotdepth"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        depth=diagnostics,
        ordering_advantage=all(
            z["ordering"]["passed"] and z["ordering"]["recent"] > 1e-10
            for z in diagnostics.values()
        ),
    )
    return final


if __name__ == "__main__":
    run(build)
