"""Recheck the Wuhan split against the district sums; do not use them in forecasts."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_unitmix import WH, WH_SHA
from .city_resale_whmix import replay
from .city_resale_whmix_source import PROTOCOL, PROTOCOL_SHA, SHEET
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_gzshare import SHEET as GZ
from .run_city_resale_gzshare import SHEET_SHA as GZ_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt
from .run_city_wuhan_supply import BRIEFS, BRIEFS_SHA

PARENT = "city-resale-landrelative-20261216-v1.json"
PARENT_SHA = "74a95ddc0c3198cd34282927ad4f59391fa0cb75740cd5feaed01d477c803bc7"
SHEET_SHA = "ed078a601f2fab3366551b3c53f1e4657c51b49149a8ae3e8724f9f9a837daec"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SHEET: SHEET_SHA, GZ: GZ_SHA})
    wh = json.loads(_verified(ROOT / SHEET, SHEET_SHA))["reports"]
    gz = json.loads(_verified(ROOT / GZ, GZ_SHA))
    districts = json.loads(_verified(OUTPUT_ROOT / WH, WH_SHA))["sources"]
    _verified(BRIEFS, BRIEFS_SHA)
    totals = {
        r["month"]: sum(v[0] for v in r["values"].values())
        for r in districts
        if r["usable"]
    }
    delta = {m: v["units"] - totals[m] for m, v in wh.items() if v["units"]}
    panel, old = read(doc, PANEL), read(doc, LAYER)
    first = min(v["retrieved"] for book in (wh, gz) for v in book.values())
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()) or any(
        w["issued_on"] >= first[:10] for g in panel.values() for w in g["windows"]
    ):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    results = {
        s: replay(g, s, cal, old[s], doc["publication_proxy"][s], wh, gz)
        for s, g in panel.items()
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_whmix")
    out["inputs"].update({WH: WH_SHA, BRIEFS.name: BRIEFS_SHA})
    path = "scripts/analysis/city_resale_whmix_source.py"
    out["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    out.update(
        post_hoc=True, independent_city_verified=False, district_difference=delta
    )
    return out


if __name__ == "__main__":
    run(build)
