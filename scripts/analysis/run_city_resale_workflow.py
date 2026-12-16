"""Reproduce calendar normalization; keep the Wenzhou snapshot out of replay."""

import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_workflow_source as evidence
from .city_fold_harness import run
from .city_registered_volume import CITIES
from .city_resale_signrefill import histories
from .city_resale_signrefill import sources as supplements
from .city_resale_workflow import (
    DAY,
    city_detail,
    counts,
    passes,
    replay,
    report,
    slopes,
)
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_localrank import PARENT as TREES
from .run_city_resale_signeddepth import history as contracts
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bankpulse-20261215-v1.json"
PARENT_SHA = "3d9685d06338c2565a2abbca949945434336679a66ed880a53112a0d6baeb9fc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WORKFLOW_PROTOCOL_20261215.md"
PROTOCOL_SHA = "ed92208f7475dbd5fde0fce939639e3ac2d3d3572592e804a679511eaecac911"
TABLE_SHA = "f343e0d351340d4b38ed0e3e1716160e505e0c68e2a6609a1e8f03632f082c17"
ARCHIVE = OUTPUT_ROOT / "city-resale-workflow-evidence-20261215-v1"


def archived(doc):
    table = evidence.SOURCE
    snap = json.loads(_verified(table, TABLE_SHA))
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, table.relative_to(ROOT).as_posix(): TABLE_SHA}
    )
    for key in (0, *evidence.YEARS):
        f = ARCHIVE / f"{key}.json"
        doc["inputs"][f.relative_to(OUTPUT_ROOT).as_posix()] = sha256(
            f.read_bytes()
        ).hexdigest()
    if evidence.build(ARCHIVE) != snap:
        raise ValueError("different extracted evidence")
    for module in ("city_resale_workflow_source", "city_resale_wenzhou"):
        path = f"scripts/analysis/{module}.py"
        doc["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return snap


def bulletin(wz, days, notices):
    at = date.fromisoformat(wz["retrieved"][:10])
    months = sorted(wz["monthly"])
    denominators = {}
    for key in months:
        start = date.fromisoformat(key + "-01")
        denominators[key] = counts(start, add_months(start, 1) - DAY, days, notices, at)
        if not denominators[key]:
            raise ValueError("missing bulletin calendar")

    def series(area, i):
        rows = []
        for m in months:
            v = wz["monthly"][m][area][i]
            rows.append({"days": denominators[m], "low": v, "high": v})
        return {"values": [r["low"] for r in rows], "steps": slopes(rows)}

    return {
        "retrieved": wz["retrieved"],
        "published": wz["published"],
        "days": denominators,
        "areas": {
            a: {k: series(a, i) for i, k in enumerate(wz["units"])}
            for a in ("all", "four_districts")
        },
    }


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    snap = archived(doc)
    cal, _ = sources(doc, books)
    actual = contracts(doc)[0]
    actual["北京"] = histories(actual["北京"], supplements())["S"]
    notices = snap["notices"]
    days = evidence.calendar(notices)
    parent = json.loads(_verified(OUTPUT_ROOT / TREES, doc["inputs"][TREES]))
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        base = parent["publication_proxy"][stage]
        lag = {"initial": 2, "revision": 1}[stage]
        seq = replay(g["windows"], base["windows"], cal, lag, actual, days, notices)
        if max(w["issued_on"] for w in seq) >= min(
            r["retrieved"][:10] for r in [*notices.values(), snap["wenzhou"]]
        ):
            raise ValueError("overlapping real and proxy clocks")
        out = results[stage] = {
            "windows": seq,
            "checks": {},
            "results": {},
            "cities": {k: city_detail(seq, k) for k in CITIES},
        }
        for k in ("primary", "joint", "external"):
            z = report(
                seq if k == "primary" else seq[19:], base["groups"][k], g["results"][k]
            )
            out["results"][k] = z
            out["checks"][k] = passes(z, k)
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_workflow"
    )
    final.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        wenzhou_snapshot_only=bulletin(snap["wenzhou"], days, notices),
    )
    return final


if __name__ == "__main__":
    run(build)
