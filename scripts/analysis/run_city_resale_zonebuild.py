"""Use the latest public regional release, including missing-table periods."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_zonebuild_source as src
from .city_fold_harness import run
from .city_resale_zonebuild import audit, extra, replay
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_zoneflow import SOURCE as SALES
from .run_city_resale_zoneflow import SOURCE_SHA as SALES_SHA
from .run_city_resale_zoneflow import reports

PARENT = "city-resale-daycapture-20261215-v1.json"
PARENT_SHA = "ff21aa2856c4ce1569285cd7f8010c987c00f94ff0ad65f3102f70b3ef4efe33"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ZONEBUILD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "b6f04e383b053acd3fa457033849f8a9788c3b7df4f16b9888ac3b7c84bcde63"

SOURCE = "city-resale-zonebuild-source-20261215-v1.json"
SOURCE_SHA = "1fe04bda96213bbd36c6e373a318ab8d85829cbafdc2f748de125a9c7740faf8"
SCRIPT = "scripts/analysis/run_city_resale_zonebuild_source.py"


def read(doc):
    payload = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, payload["script_sha256"])
    stamp = datetime.fromisoformat(payload["input_available_at"])
    old = json.loads(_verified(OUTPUT_ROOT / SALES, SALES_SHA))
    if (
        payload["kind"] != "city_resale_zonebuild_source_v1"
        or payload["historical_vintage_verified"] is not False
        or payload["parent_sha256"] != SALES_SHA
        or payload["protocol_sha256"] != PROTOCOL_SHA
        or payload["units"] != src.UNITS
        or payload["parent_available_at"] != old["input_available_at"]
        or stamp.tzinfo != BEIJING
        or not datetime.fromisoformat(payload["parent_available_at"])
        <= stamp
        <= datetime.now(BEIJING)
    ):
        raise ValueError("wrong investment source")
    for row, r in zip(payload["sources"], reports(doc), strict=True):
        m = r["observation_month"]
        if any(row[k] != v for k, v in r.items()) or row["missing_table"] != (
            m in src.NO_TABLE
        ):
            raise ValueError("inconsistent sales")
        if r["excluded"] or row["missing_table"]:
            if row["investment"] is not None:
                raise ValueError("filled gap")
        else:
            src.validate(row["investment"], r["sales"])
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][SCRIPT] = payload["script_sha256"]
    return payload["sources"], stamp.isoformat()


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    series, taken = read(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], series)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["investment"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = audit(tape if k == "primary" else tape[19:], members)
            out["investment"][k] = d
            good = extra(z, d)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_zonebuild"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(independent_city_verified=False, zonebuild_available_at=taken)
    return final


if __name__ == "__main__":
    run(build)
