"""Compare record local setbacks to raw price changes, with policy dates masked."""

from . import city_resale_quotatail as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-quotaprint-20261216-v1.json"
PARENT_SHA = "be5e78eabe4ab19a5daee592cd6a236d785c4a03814f899e12a4f36d2a047a5e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QUOTATAIL_PROTOCOL_20261216.md"
PROTOCOL_SHA = "00154ef48660db3b0ea322b9c8ae1affd1155b2e50c6b083b0b0584a0a4c163c"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    results = {}
    for stage, g in panel.items():
        tape = model.replay(g, stage, cal)
        z = results[stage] = score(g, tape, cal)
        model.audit(z, doc["publication_proxy"][stage]["rows"])
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_quotatail"
    )
    out.update(independent_city_verified=False, post_hoc=True)
    return out


if __name__ == "__main__":
    run(build)
