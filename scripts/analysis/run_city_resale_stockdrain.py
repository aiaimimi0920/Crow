"""Evaluate same-edition demand corroboration against the unmodified J tape."""

import json
from datetime import datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_stockdrain import audit, replay
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_stockdrain_source import (
    FACTS,
    FACTS_SHA,
    PARENT,
    PARENT_SHA,
    PROTOCOL,
    PROTOCOL_SHA,
    TURN,
    TURN_SHA,
    aligned,
)
from .run_city_resale_stockyear import inputs
from .run_city_resale_trail import corrected, receipt

WOW = "city-resale-stockdrain-source-20261215-v1.json"
WOW_SHA = "2c6787361ac2f48ec85c25a35ae0256a4631fe93090ad827c4987aee9150bad2"
SCRIPT = "scripts/analysis/run_city_resale_stockdrain_source.py"


def weekly_inputs(doc):
    stock, stamp = inputs(doc)
    data = json.loads(_verified(OUTPUT_ROOT / WOW, WOW_SHA))
    _verified(ROOT / SCRIPT, data["script_sha256"])
    doc["inputs"][WOW] = WOW_SHA
    doc["code_sha256"][SCRIPT] = data["script_sha256"]
    if (
        data["protocol_sha256"] != PROTOCOL_SHA
        or data["inputs"] != {FACTS: FACTS_SHA, TURN: TURN_SHA}
        or doc["inputs"][TURN] != TURN_SHA
        or datetime.fromisoformat(data["input_available_at"])
        < datetime.fromisoformat(stamp)
    ):
        raise ValueError("unexpected weekly inputs")
    boc = {}
    for name in ("PULSE", "CLOSE"):
        path = f"docs/analysis/six-month/CITY_RESALE_{name}_SOURCES_20261214.json"
        raw = json.loads(_verified(ROOT / path, doc["sources"][path]))
        if raw["fields"][:2] != ["weekly_sqm", "wow_tenths"]:
            raise ValueError("unexpected BOC columns")
        for r in raw["reports"]:
            if r["status"] == "candidate":
                boc[r["id"]] = r
    out = {}
    for r in stock:
        if r["source"] == "BOC":
            f = boc[r["code"]]
            if r["sha256"] != f["pdf"][1]:
                raise ValueError("unmatched BOC report")
            cities = {k: v[:2] for k, v in f["rows"].items()}
            out[r["code"]] = {"source": "BOC", "cities": cities}
    flows = json.loads(_verified(OUTPUT_ROOT / TURN, TURN_SHA))["sources"]
    for r, f in aligned(stock, flows):
        wow = data["weekly_wow_pct"][r["code"]]
        if wow.keys() != f["cities"].keys():
            raise ValueError("unmatched GJ city")
        cities = {k: [v[0], wow[k]] for k, v in f["cities"].items()}
        out[r["code"]] = {"source": "GJ", "cities": cities}
    return out, data["input_available_at"]


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    weekly, stamp = weekly_inputs(doc)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, weekly)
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
                        stat = info["subsets"][source]["pairs"]["P"]
                        ok = ok and stat["net"] > 0 and stat["mae_delta_pp"] <= 0
                out["checks"][k] = ok
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_stockdrain"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False, post_hoc=True, stockdrain_available_at=stamp
    )
    return final


if __name__ == "__main__":
    run(build)
