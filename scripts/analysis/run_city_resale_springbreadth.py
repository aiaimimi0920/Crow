"""Apply a deterministic calendar at each edition's own price vintage."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_callpair import LEDGER, TRUST, edition
from .city_resale_springbreadth import accepted, ceiling, evaluate, replay, signals
from .city_resale_springprint import calendar, unique
from .city_resale_springprint import replay as original
from .run_city_regime import _verified
from .run_city_resale_bandbridge import WAVE
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-springprint-20261214-v1.json"
PARENT_SHA = "fe0c224825503821fde152dc9b43062af03f55876f765285c7b4515be10a347f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPRINGBREADTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0742fb1a0048fafac08d60cbd7701c59f4bdf5ccda4531b698e8dd591698b185"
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
    paired = {}
    for stage in ("initial", "revision"):
        panels = edition(
            stage, proxy, markets, books, bands, ledger[stage], trust[stage]
        )
        prior = {**wave[stage]["results"], **wave[stage]["transfer"]}
        base = doc["publication_proxy"][stage]["results"]
        shared = {w["origin"]: signals(w, books[False]) for w in panels["joint"]}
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
            book = books[name == "market16"]
            calls = original(rows, book, holidays, actions)
            signal = (
                {w["origin"]: signals(w, book) for w in rows}
                if name.startswith("market")
                else shared
            )
            seq = replay(calls, signal, holidays)
            stats[name], paired[stage + "/" + name] = evaluate(
                seq, holidays, base[name]
            )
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
    output = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_springbreadth"
    )
    output["ceiling"] = {
        tag: ceiling(paired, [y for y in range(2014, 2026) if y != excluded])
        for tag, excluded in (("all", None), ("outside", 2023))
    }
    return output


if __name__ == "__main__":
    run(build)
