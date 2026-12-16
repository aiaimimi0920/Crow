"""Measure the value of credit confirmation on the original local quote dates."""

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_askcredit import replay
from .city_resale_askturn import load as local_sources
from .city_resale_mortgagecost import register
from .city_sector_source import load
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_mortgagecost import CSV
from .run_city_resale_mortgagecost import SOURCE_SHA as RATE_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_sectorwatch import SOURCE, SOURCE_SHA
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-sectorearly-20261217-v1.json"
PARENT_SHA = "ef03edc3eab0d90baef8db750a748c67ceae5ba09cb564382b49f39f1fda110c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ASKCREDIT_PROTOCOL_20261217.md"
PROTOCOL_SHA = "879ae60dd1f4704f7135bac5951065af6fa46c29186dba1a108323900c3968aa"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    book = load(_verified(ROOT / SOURCE, SOURCE_SHA))
    loans = register(_verified(CSV, RATE_SHA))
    reports, weeks, _ = local_sources(doc)
    if (
        any(v["windows"] for g in doc["retrieval"].values() for v in g.values())
        or min(
            min(r["received"][:10] for rows in reports.values() for r in rows),
            min(
                r["retrieved"][:10]
                for entries in (book, loans)
                for r in entries.values()
            ),
            min(str(w["checked"]) for w in weeks.values() if "checked" in w),
        )
        <= panel["revision"]["windows"][-1]["issued_on"]
    ):
        raise ValueError("review actual clocks")
    span, mirror, prior = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror", "sectorjoint")
    ]
    results = replay(panel, old, cal, prior, book, loans, span, mirror, reports, weeks)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_askcredit"
    )
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
