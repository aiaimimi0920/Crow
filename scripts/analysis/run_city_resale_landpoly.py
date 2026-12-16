"""Recheck with Poly's original disclosure dates and verified project purposes."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_landpoly import replay
from .city_resale_landpoly_source import SHEET
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-landentry-20261216-v1.json"
PARENT_SHA = "be9dd7f8920c3eec48227880708251b8606f5a9ad1b8da3f2086b5217c7db9d8"
SHEET_SHA = "d65264a9c44cc2781929e7c98d68794e323ebb53fe1c25403e30d3141fed282e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LANDPOLY_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ad9c27b27c7da74e59b0cbfad85612552e3190722fac6160d874d2a20b48b174"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    data = json.loads(_verified(ROOT / SHEET, SHEET_SHA))
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SHEET: SHEET_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    first = min(r["retrieved"] for r in data["poly"]["reports"].values())
    if any(w["issued_on"] >= first[:10] for g in panel.values() for w in g["windows"]):
        raise ValueError("review live boundary")
    results = {
        s: replay(g, s, cal, old[s], data, doc["publication_proxy"][s])
        for s, g in panel.items()
    }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_landpoly"
    )
    source = "scripts/analysis/city_resale_landpoly_source.py"
    out["code_sha256"][source] = sha256((ROOT / source).read_bytes()).hexdigest()
    out.update(
        post_hoc=True, independent_city_verified=False, first_poly_retrieval=first
    )
    return out


if __name__ == "__main__":
    run(build)
