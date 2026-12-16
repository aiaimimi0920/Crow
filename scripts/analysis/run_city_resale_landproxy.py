"""Pair published national land and still observable financial analogues at issue time."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_banktrade import scope
from .city_resale_landproxy import replay, series, split, stronger, validate
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_builder import funding
from .run_city_resale_flatfill import sources
from .run_city_resale_funddiff import load
from .run_city_resale_landproxy_source import FACTS_SHA, PROTOCOL, PROTOCOL_SHA, UNITS
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankshift-20261215-v1.json"
PARENT_SHA = "e0bcebef8f434e60dbcd093f26d38b875f8239d25c02adc1f8d2d5e8adffc676"
SOURCE = "city-resale-landproxy-source-20261215-v1.json"
SOURCE_SHA = "3cd54d1f2a076a85ea2b3957fe70af9bd251cb29c4d2bb9b8398ab8f58b1af54"
SCRIPT = "scripts/analysis/run_city_resale_landproxy_source.py"


def read(doc):
    raw = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, raw["script_sha256"])
    stamp = datetime.fromisoformat(raw["input_available_at"])
    reports = raw["reports"]
    records = supplies(doc)
    buyer, start = load(doc, records)
    dev, _, taken = funding(doc, buyer, start)
    if (
        raw["protocol_sha256"] != PROTOCOL_SHA
        or raw["kind"] != "city_resale_landproxy_source_v1"
        or raw["parent_sha256"] != FACTS_SHA
        or raw["historical_vintage_verified"] is not False
        or raw["units"] != UNITS
        or stamp.tzinfo != BEIJING
        or not datetime.fromisoformat(taken) <= stamp <= datetime.now(BEIJING)
        or list(reports) != [r["observation_month"] for r in records]
    ):
        raise ValueError("inconsistent land metadata")
    for r in records:
        m = r["observation_month"]
        q = reports[m]
        v = q["land"]
        if (
            any(
                q[k] != r[k] for k in ("source_url", "snapshot_sha256", "public_by_day")
            )
            or (v is None) != (m >= "2023")
            or (
                v is not None
                and (
                    len(v) != 4
                    or any(type(n) is not int for n in v)
                    or min(v[::2]) <= 0
                    or min(v[1::2]) <= -1000
                )
            )
        ):
            raise ValueError("inconsistent land record")
    doc["inputs"][SOURCE] = SOURCE_SHA
    doc["code_sha256"][SCRIPT] = raw["script_sha256"]
    return series(records, dev, reports), stamp.isoformat()


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    rows, taken = read(doc)
    stats = validate(rows)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], rows)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
            "scope": {},
        }
        out["split"] = {}
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            out["scope"][k] = scope(seq, members)
            out["split"][k] = split(seq, members)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and stronger(
                    stats, z, out["split"][k]
                )
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_landproxy"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        landproxy_available_at=taken,
        land_proxy=rows,
        transfer=stats,
    )
    return final


if __name__ == "__main__":
    run(build)
