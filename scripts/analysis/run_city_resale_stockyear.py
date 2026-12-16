"""Compare two independent inventories in separate periods, on frozen targets."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_stockyear import audit, diagnostics, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_stockyear_source import (
    PARENT,
    PARENT_SHA,
    PROTOCOL,
    PROTOCOL_SHA,
    editions,
)
from .run_city_resale_trail import corrected, receipt

FACTS = "city-resale-stockyear-source-20261215-v1.json"
FACTS_SHA = "8ca89aff821d125fb7fc03aa0e8a586b149f9fd8cb9560372cef377353810e7c"
EXTRACTOR = "scripts/analysis/run_city_resale_stockyear_source.py"


def inputs(doc):
    data = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    _verified(ROOT / EXTRACTOR, data["script_sha256"])
    doc["inputs"][FACTS] = FACTS_SHA
    doc["code_sha256"][EXTRACTOR] = data["script_sha256"]
    if data["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("wrong source protocol")
    groups = doc["publication_proxy"]["initial"]["groups"]
    allowed = set(groups["joint"]) | set(groups["market16"])
    stamp = datetime.fromisoformat(data["input_available_at"])
    seen = set()
    for (_, _, info), r in zip(editions(doc), data["editions"], strict=True):
        if (
            r["code"] in seen
            or any(r[k] != v for k, v in info.items())
            or r["ready"] < max(r["listed"], r["cover"])
            or not r["cities"].keys() <= allowed
            or not r["ready"] <= r["retrieved"][:10]
            or datetime.fromisoformat(r["retrieved"]) > stamp
        ):
            raise ValueError("invalid stock edition")
        seen.add(r["code"])
    return data["editions"], stamp.isoformat()


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    rows, stamp = inputs(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], rows)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "checks": {},
            "results": {},
            "audit": {},
        }
        for k, members in g["groups"].items():
            seq = tape if k == "primary" else tape[19:]
            z = report(seq, members, g["results"][k])
            out["results"][k] = z
            info = out["audit"][k] = audit(seq, members)
            if k in REQUIRED:
                ok = passes(z, "P")
                if k == "joint":
                    for source in ("BOC", "GJ"):
                        stat = info["subsets"][source]["P"]
                        ok = ok and stat["net"] > 0 and stat["mae_delta_pp"] <= 0
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_stockyear"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        post_hoc=True,
        stockyear_available_at=stamp,
        units=diagnostics(rows),
    )
    return final


if __name__ == "__main__":
    run(build)
