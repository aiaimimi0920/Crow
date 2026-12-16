"""Audit turnover timing against identical candidates and same-count placebo weeks."""

import json
from collections import Counter
from datetime import datetime

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_tierflow import audit, replay
from .city_resale_tierflow_source import TABLE
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-brakelead-20261215-v1.json"
PARENT_SHA = "60240050571ea418b0fdd9ba3af11341897d07589cd436e5000477634ca76d5e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TIERFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "17a0641503dbc911c54a24da5174a9dc6c61a973a47efb2c1f89308df29a89f0"
SOURCE = "scripts/analysis/city_resale_tierflow_source.py"
SOURCE_SHA = "dcbdc4fcfb600027db48e4bf1680e02ec9ee10c76b9a030736eacb4d72621b62"
TABLE_SHA = "1b9125e2b1d5e7ca18baa546e98290cd66f2fa02c55d659c3db5951f03d805bb"


def load(doc):
    _verified(ROOT / SOURCE, SOURCE_SHA)
    data = json.loads(_verified(TABLE, TABLE_SHA))
    doc["code_sha256"][SOURCE] = SOURCE_SHA
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, TABLE.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    stamp = datetime.fromisoformat(data["extracted_at"])
    if stamp.tzinfo != BEIJING or stamp > datetime.now(BEIJING):
        raise ValueError("invalid extraction clock")
    rows = data["reports"]
    if [r["day"] for r in rows] != sorted({r["day"] for r in rows}):
        raise ValueError("ambiguous report order")
    for row in [*rows, *data["catalogs"], data["mapping"]]:
        taken = datetime.fromisoformat(row["retrieved"])
        if taken.tzinfo != BEIJING or taken > stamp:
            raise ValueError("invalid source clock")
    return data


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    data = load(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], data)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "audit": {},
            "coverage": Counter(
                w["tier_flow"].get("skip", "ok")
                for w in tape
                if w["origin"] >= "2023-07-01"
            ),
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            stats = out["audit"][k] = audit(seq, members)
            counts = stats["counts"]
            if any(counts[a] != z["all"]["pairs"][a + "-J"]["net"] for a in "PABCD"):
                raise ValueError("different action totals")
            if k in REQUIRED:
                other = stats["null"]["max_other"]
                out["checks"][k] = (
                    passes(z, "P")
                    and all(counts["P"] > counts[a] for a in "ABCD")
                    and audit(seq[-58:], members)["counts"]["P"] > 0
                    and (
                        k != "joint"
                        or (
                            counts["outside"] > 0
                            and other is not None
                            and counts["P"] > other
                        )
                    )
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_tierflow"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        tierflow_available_at=data["extracted_at"],
        independent_city_verified=False,
        post_hoc=True,
    )
    return final


if __name__ == "__main__":
    run(build)
