"""Rebuild labor from verified inputs on the historical publication clock."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_labor import load, replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-synthcold-20261216-v1.json"
PARENT_SHA = "b58280470d5c6e50bf21216da973b9e92242155b9398fc3c05a2f2258abe7d7d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LABOR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "afc4dba04b8326ac6d29a8b86dc9e4f2b180cf4f43a0e425330e9be0fa38a628"


SOURCE = "docs/analysis/six-month/nbs-labor-20261216.csv"
SOURCE_SHA = "7e8a6f4ded5c8b29ebe0ae9bd98ad2d62af391a974c4a23d3cae9d2a7c4558c3"
READER = "scripts/analysis/city_labor_source.py"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    surveys = load(_verified(ROOT / SOURCE, SOURCE_SHA))
    doc["sources"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][READER] = sha256((ROOT / READER).read_bytes()).hexdigest()
    span, mirror = [
        read(doc, "city-resale-" + j + "-20261216-v1.json")
        for j in ("dipspan", "dipmirror")
    ]
    results = replay(panel, old, cal, doc["publication_proxy"], surveys, span, mirror)
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_labor")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
