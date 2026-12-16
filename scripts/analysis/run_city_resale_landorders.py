"""Use signed sales only when every individual monthly source is already public."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landorders import replay
from .city_resale_landorders_source import SHEET
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_landpoly import PARENT as ENTRY
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_pipeline import supplies
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-landpoly-20261216-v1.json"
PARENT_SHA = "8488c3859b617dc87bf3e74cfdcbd3fce8594d2d109432b1d1ac644ad975572c"
SHEET_SHA = "8d79c8c0387f00f292bc914738dfa708438a812c5d9157d30807dccdd02c0469"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LANDORDERS_PROTOCOL_20261216.md"
PROTOCOL_SHA = "caaebf720382a03364f5a17f1519f9bb3eff3d6c2ae81c16dcef60d8ef22834d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    data = json.loads(_verified(ROOT / SHEET, SHEET_SHA))
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SHEET: SHEET_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old, entry = read(doc, PANEL), read(doc, LAYER), read(doc, ENTRY)
    first = min(
        r["retrieved"] for book in data.values() for r in book["reports"].values()
    )
    if any(w["issued_on"] >= first[:10] for g in panel.values() for w in g["windows"]):
        raise ValueError("review live boundary")
    official = {r["observation_month"]: r["public_by_day"] for r in supplies(doc)}
    results = {
        s: replay(
            g, s, cal, old[s], data, entry[s], doc["publication_proxy"][s], official
        )
        for s, g in panel.items()
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_landorders"
    )
    source = "scripts/analysis/city_resale_landorders_source.py"
    out["code_sha256"][source] = sha256((ROOT / source).read_bytes()).hexdigest()
    out.update(
        post_hoc=True, independent_city_verified=False, first_sales_retrieval=first
    )
    return out


if __name__ == "__main__":
    run(build)
