"""Replay the two recovered training inputs separately from unobserved scenarios."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_gapseed as model
from . import city_resale_gapseed_source as supplement
from . import city_revision_newhome_source as original
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-oldturn-20261214-v1.json"
PARENT_SHA = "6b47a0491f7a17fb6442e5f9c4a3b4c7a0143b49ea0ea3391213bb2225008ff3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_GAPSEED_PROTOCOL_20261214.md"
PROTOCOL_SHA = "cd02ab00520ac0a47f443aa1c73d3853aee42827c2a20072705bf67c27a0b6e6"
CSV_SHA = "4d84fd27c808b3fcc4b52d3c55588c28da8081af591ee1339d542a0b508c498f"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    paired = calendars(doc, books)
    f = "scripts/analysis/city_resale_gapseed_source.py"
    doc["code_sha256"][f] = sha256((ROOT / f).read_bytes()).hexdigest()
    doc["sources"][supplement.CSV.relative_to(ROOT).as_posix()] = CSV_SHA
    cal = original.decode(
        _verified(
            original.CSV, doc["sources"][original.CSV.relative_to(ROOT).as_posix()]
        )
    )
    if supplement.MONTH in cal:
        raise ValueError("duplicate extract")
    cal.update(supplement.decode(_verified(supplement.CSV, CSV_SHA)))
    initial = {w["origin"]: w for w in proxy["primary"]["initial"]["windows"][:19]}
    cases = model.scenarios(doc["early"], initial, cal)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "B", "G": "G"},
        [(*pair, cases) for pair in paired],
    )
    out = receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_gapseed")
    out["early"] = cases["B"]
    out["supplement"] = supplement.evidence()
    return out


if __name__ == "__main__":
    run(build)
