"""Apply a deterministic calendar at each edition's own price vintage."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_springprint import accepted, calendar, evaluate, replay, unique
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-banduncensor-20261214-v1.json"
PARENT_SHA = "0c5830376578cb3622c963045be5119d069491eb5f9e9b14238a17e98107884f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPRINGPRINT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "4c487d3e5236e3104a9b3e33fd8f45ac04dec55d97ab1d1a76f325c098788ca1"
DATES = "docs/analysis/six-month/CITY_RESALE_SPRINGPRINT_DATES_20261214.csv"
DATES_SHA = "017a099369bc10fdcd8967ed82e02765bfb9ae07e927475ab911569295b3b3eb"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, DATES: DATES_SHA})
    holidays = calendar(_verified(ROOT / DATES, DATES_SHA))

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    ledger, trust, wave = map(read, (LEDGER, TRUST, WAVE))
    bands = sizes(doc, books)
    result = {}
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        base = {**ledger[stage]["results"], **ledger[stage]["transfer"]}
        stats = {}
        for name, rows in panels.items():
            actions = set()
            if stage == "revision":
                actions = {
                    (t, k)
                    for _, k, _, t, flags, *_ in prior[name]["all"]["audit"][
                        "switches"
                    ]["records"]
                    if "B" in flags
                }
            seq = replay(rows, books[name == "market16"], holidays, actions)
            stats[name] = evaluate(seq, holidays, base[name], prior[name])
        result[stage] = {"results": stats, "checks": {}}
    for name in result["initial"]["results"]:
        tape = [
            row
            for q in result.values()
            for row in q["results"][name]["all"]["audit"]["ledger"]
        ]
        for q in result.values():
            z = q["results"][name]
            z["unique"] = unique(tape)
            q["checks"][name] = accepted(z)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_springprint"
    )


if __name__ == "__main__":
    run(build)
