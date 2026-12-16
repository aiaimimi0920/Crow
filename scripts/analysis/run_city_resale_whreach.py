"""Same-publication reconstruction, with a separate district-only clock."""

import json

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_registered_volume import CSV, FILES
from .city_resale_unitmix import gz_rows, wh_rows
from .city_resale_whmix_source import SHEET
from .city_resale_whreach import replay
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt
from .run_city_wuhan_supply import BRIEFS

PARENT = "city-resale-whmix-20261216-v1.json"
PARENT_SHA = "8ceeb9bd9be39f52b401b1eb92c24b9ef7001f2c5cd1f216727c895e80f0b03e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WHREACH_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ae824f67c8553754a0b6c5ba8ace52d80360efb6ad5053f5127afefc8d75e4a4"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, CSV.relative_to(ROOT).as_posix(): FILES[CSV]}
    )
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    wh = json.loads(_verified(ROOT / SHEET, doc["sources"][SHEET]))["reports"]
    for r in json.loads(_verified(BRIEFS, doc["inputs"][BRIEFS.name]))["sources"]:
        wh[r["observation_month"]]["sales"] = r["sales"]
    districts = {"武汉": wh_rows(doc), "广州": gz_rows(doc)}
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    results = {
        s: replay(g, s, cal, old[s], doc["publication_proxy"][s], wh, districts)
        for s, g in panel.items()
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_whreach")
    out.update(post_hoc=True, independent_city_verified=False)
    return out


if __name__ == "__main__":
    run(build)
