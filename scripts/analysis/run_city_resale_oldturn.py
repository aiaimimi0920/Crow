"""Backfill only the eligible training tape; keep the evaluation panel frozen."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_oldturn as model
from . import city_revision_newhome_source as source
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-priced-20261214-v1.json"
PARENT_SHA = "cbde8f7043aaf2abd5d0ac4c78d36138def89fd7f965c70d1965a5f02e76ca9a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OLDTURN_PROTOCOL_20261214.md"
PROTOCOL_SHA = "dc253bc65672bc239c61d5f529788d5fc7884751c8df61ad16b1835c4cc6e5a7"
EARLY = "city-resale-prepanel-20261214-v1.json"
EARLY_SHA = "68624f024d17ab848fd949f3c1d2cf20eabd3c9bee1318db724db461de454c28"
OLD = "city-revision-newhome-20261213-v1.json"
OLD_SHA = "f331639cc997d2c5ea0af1c6cf3427869f950cfbc8a57fe2453f0425a5f8fb06"


def load(doc, proxy, main):
    local = json.loads(_verified(OUTPUT_ROOT / EARLY, EARLY_SHA))
    new = json.loads(_verified(OUTPUT_ROOT / OLD, OLD_SHA))
    doc["inputs"].update({EARLY: EARLY_SHA, OLD: OLD_SHA})
    for name in ("city_revision_newhome_source", "city_early_cross_source"):
        f = "scripts/analysis/" + name + ".py"
        digest = (new if "newhome" in name else local)["code_sha256"][f]
        _verified(ROOT / f, digest)
        doc["code_sha256"][f] = digest
    csv_sha = new["newhome_csv_sha256"]
    _verified(source.PROTOCOL, source.PROTOCOL_SHA)
    doc["sources"][source.CSV.relative_to(ROOT).as_posix()] = csv_sha
    doc["sources"][source.PROTOCOL.relative_to(ROOT).as_posix()] = source.PROTOCOL_SHA
    cal = source.decode(_verified(source.CSV, csv_sha))
    for m, r in main.items():
        key = str(m)[:7]
        if key in cal:
            raise ValueError("overlapping inputs")
        cal[key] = (r["public_by_day"], {k: v[0] for k, v in r["ticks"].items()})
    clocks = {s: proxy["primary"][s]["windows"][:19] for s in ("initial", "revision")}
    return model.early(local["publication_proxy"], clocks, cal)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    paired = calendars(doc, books)
    seed = load(doc, proxy, paired[0][1])
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "B", "G": "D", "P": "P"},
        [(*pair, seed) for pair in paired],
    )
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_oldturn")
    out["early"] = seed
    return out


if __name__ == "__main__":
    run(build)
