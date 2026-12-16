"""Paired replay, using published same-period comparisons only after they exist."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_resale_yearmean import audit, check, inspect, replay
from .city_resale_yearmean_source import (
    MODULE,
    PARENT,
    PARENT_SHA,
    PROTOCOL,
    PROTOCOL_SHA,
)
from .run_city_regime import _verified
from .run_city_resale_bloctest import passes
from .run_city_resale_breadthquota import report
from .run_city_resale_flatfill import sources
from .run_city_resale_pacebudget import REQUIRED
from .run_city_resale_trail import corrected, receipt

FACTS = "city-resale-yearmean-source-20261215-v1.json"
FACTS_SHA = "0f27f9aa1cf60ce0b118e8b20e9aa801e8942534a7ed468cf487c9b5561d3fc9"


def read(doc, books):
    data = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    if data["protocol_sha256"] != PROTOCOL_SHA or data["parent_sha256"] != PARENT_SHA:
        raise ValueError("wrong receipt")
    _verified(ROOT / MODULE, data["source_sha256"])
    doc["code_sha256"][MODULE] = data["source_sha256"]
    doc["inputs"][FACTS] = FACTS_SHA
    panels: dict[str, dict] = {}
    for left, right in calendars(doc, books):
        for tag, book in (("resale", left), ("new", right)):
            panel = panels.setdefault(tag, {})
            for m, row in book.items():
                panel.setdefault(m, {}).update(row["ticks"])
    printed = {}
    for m, info in data["sources"].items():
        d = date.fromisoformat(m + "-01")
        base = books[0][d]
        if (
            info["public_by_day"] != base["public_by_day"]
            or info["pages"] != base["market_pages"]
        ):
            raise ValueError("different release")
        printed[d] = info
    stamp = data["input_available_at"]
    if datetime.fromisoformat(stamp) > datetime.now().astimezone() or any(
        w["issued_on"] >= stamp[:10]
        for g in doc["publication_proxy"].values()
        for w in g["windows"]
    ):
        raise ValueError("review actual clock")
    return panels, printed, stamp


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval")
    cal, _ = sources(doc, books)
    panels, printed, stamp = read(doc, books)
    results: dict[str, dict] = {}
    for stage, g in doc["publication_proxy"].items():
        tape = replay(g, cal, {"initial": 2, "revision": 1}[stage], panels, printed)
        out = results[stage] = {
            "windows": tape,
            "groups": g["groups"],
            "results": {},
            "checks": {},
        }
        out["yearmean"] = {}
        for k, members in g["groups"].items():
            z = report(tape if k == "primary" else tape[19:], members, g["results"][k])
            out["results"][k] = z
            d = audit(tape if k == "primary" else tape[19:], members)
            out["yearmean"][k] = d
            good = check(z, d)
            if k in REQUIRED:
                out["checks"][k] = passes(z, "P") and good
    final = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_yearmean"
    )
    final.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    final.update(
        independent_city_verified=False,
        yearmean_available_at=stamp,
        comparison=inspect(panels, printed),
    )
    return final


if __name__ == "__main__":
    run(build)
