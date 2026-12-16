"""Match archived banker releases to the unchanged issue calendar."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_bankpulse import passes, replay, report
from .city_resale_bankpulse_source import TABLE, parse
from .run_city_regime import _verified
from .run_city_resale_localrank import PARENT as TREES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-creditwedge-20261215-v1.json"
PARENT_SHA = "af715d2964f015565ced94a0beeedaa54985226affabcd4680638b27cc7f63a6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKPULSE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e485131f6a05972bd5cfad9afab852135ffbf67a1c54fd0beb96fe89bcf9f017"
TABLE_SHA = "360fdb497fed512764c5e6247ab1a03043e09b97c1e59dc31538813ea5b055cd"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    src = "scripts/analysis/city_resale_bankpulse_source.py"
    doc["code_sha256"][src] = sha256((ROOT / src).read_bytes()).hexdigest()
    parent = json.loads(_verified(OUTPUT_ROOT / TREES, doc["inputs"][TREES]))
    cal = parse(_verified(TABLE, TABLE_SHA))
    retrieved = [r["taken"] for r in cal.values()]
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        groups = parent["publication_proxy"][stage]["groups"]
        rows = replay(g["windows"], cal)
        if max(w["issued_on"] for w in rows) >= min(retrieved)[:10]:
            raise ValueError("real release clock overlaps simulation")
        out = results[stage] = {"windows": rows, "checks": {}, "results": {}}
        for k in ("primary", "external", "joint", "market16"):
            z = report(
                rows if k == "primary" else rows[19:], groups[k], g["results"][k]
            )
            out["results"][k] = z
            out["checks"][k] = passes(z, k in ("primary", "joint"))
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankpulse"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        first_survey_retrieved=min(retrieved),
        last_survey_retrieved=max(retrieved),
    )
    return final


if __name__ == "__main__":
    run(build)
