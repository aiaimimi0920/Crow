"""Re-use frozen city calls and compare housing costs against general loans."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_creditwedge import passes, replay, report
from .city_resale_creditwedge_source import TABLE, rates
from .city_resale_mortgagecost import register
from .city_resale_mortgagecost_source import CSV
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_localrank import PARENT as TREES
from .run_city_resale_mortgagecost import SOURCE_SHA
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-rankalert-20261215-v1.json"
PARENT_SHA = "0bfd8a0e53d0ef220ad0bc1540fd5f51e4654f7cdd77fb0954b9681b299fefad"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CREDITWEDGE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "934a4650cb38c229ffcd24ed27c251df349aaf0b9b7f2a8b07277e63262113fb"
TABLE_SHA = "43bd265afee126e8cee4fe6f78150a73edfeb9b511e5866e22f4d7ce1c5e8134"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    src = "scripts/analysis/city_resale_creditwedge_source.py"
    doc["code_sha256"][src] = sha256((ROOT / src).read_bytes()).hexdigest()
    cal, _ = sources(doc, books)
    parent = json.loads(_verified(OUTPUT_ROOT / TREES, doc["inputs"][TREES]))
    series = rates(register(_verified(CSV, SOURCE_SHA)), _verified(TABLE, TABLE_SHA))
    retrieved = [r["retrieved"] for r in series["H"].values()]
    results: dict[str, dict] = {}
    for stage, lag in (("initial", 2), ("revision", 1)):
        g = parent["publication_proxy"][stage]
        rows = replay(g["windows"], cal, lag, series)
        if max(w["issued_on"] for w in rows) >= min(retrieved)[:10]:
            raise ValueError("actual rate clock overlaps simulated period")
        out = results[stage] = {"checks": {}, "results": {}, "windows": rows}
        for k in ("primary", "joint", "external", "market16"):
            z = report(
                rows if k == "primary" else rows[19:], g["groups"][k], g["results"][k]
            )
            out["results"][k] = z
            out["checks"][k] = passes(z, k in ("primary", "joint"))
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_creditwedge"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        first_retrieved_rate=min(retrieved),
        last_retrieved_rate=max(retrieved),
    )
    return final


if __name__ == "__main__":
    run(build)
