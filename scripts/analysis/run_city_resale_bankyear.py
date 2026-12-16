"""Replay the three dated local balance series on the sealed A panel."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_bankyear as model
from . import city_resale_fanbrake as base
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_localbank import BJ, WH, WH_SHA, XM, calendar
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shiearly-20261216-v1.json"
PARENT_SHA = "46c07eaa5bb25b3a4871561980c4ef6f88b7f6e25d171200a0dbeb610acaeb05"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANKYEAR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d09fc28ea74ba307390dd7d3e54944ef643bc3002b336ed35477b1e0ce299a51"
EXTRA = {
    "scripts/analysis/run_city_resale_localbank.py": "148120235ca50ae7e6bcd63f2a528c3656afe655e05fa8a61882db4b9b14812e",
    "scripts/analysis/city_beijing_credit.py": "a58bdc3e4fffcefcb89cb20569257bb0c4b2b025d920cd81ecdef1662e5f5610",
}


def local(doc):
    for f, h in EXTRA.items():
        _verified(ROOT / f, h)
        doc["code_sha256"][f] = h
    doc["inputs"][WH] = WH_SHA
    stamps = []
    banks = {}
    for k, name in [("武汉", WH), ("北京", BJ.name), ("厦门", XM.name)]:
        raw = json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))
        rows = raw["sources"]
        stamp = raw["input_available_at"] if k == "武汉" else None
        banks[k] = calendar(rows, "publication_proxy", stamp)
        stamps.append(stamp or min(r["input_available_at"] for r in rows))
    return banks, min(stamps)


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    banks, stamp = local(doc)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("real retrieval clock")

        def evaluate(delay, g=g, stage=stage):
            tape = model.replay(g, cal, stage, banks, delay)
            report = score(g, tape, cal)
            model.summarize(report)
            if not delay:
                report["loss"] = base.loss(g, tape)
            return report

        z = results[stage] = evaluate(0)
        late = z["delayed"] = evaluate(7)
        for tag, signal in z["signal"].items():
            delayed = late["audit"][tag]["P"]
            s = z["results"][tag]["all"]["scores"]
            z["checks"]["extra_" + tag] = (
                all(
                    s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                    for a in "BCD"
                )
                and all(
                    signal[k]["net"] > 0 and signal[k]["delta"] <= 0
                    for k in ("clean", "outside")
                )
                and delayed["net"] >= 0
                and delayed["delta"] <= 0
                and z["loss"][tag]["passed"]
            )
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bankyear"
    )
    out.update(
        post_hoc=True, independent_city_verified=False, first_bank_retrieval=stamp
    )
    return out


if __name__ == "__main__":
    run(build)
