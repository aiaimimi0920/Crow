"""As-of monthly Xiamen and quarterly Fuzhou provident-fund experiment."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_provident as model
from .city_fold_harness import run
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-quartileedge-20261216-v1.json"
PARENT_SHA = "f67f781cf72336fd7a085d4c26827527823212167f5a73c63a7f55a590f1e63d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PROVIDENT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "cf20bc17feee79d6c954c4493a936b291a64f53b4497858c58357dfc131459e0"


def study(g, cal, books, delay):
    tape = model.replay(g, books, delay)
    z = score(g, tape, cal)
    z["signals"] = {w["origin"]: w["signals"] for w in tape}
    z["detail"] = {k: model.detail(tape, g, z["audit"]["other48"], k) for k in books}
    return z


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review acquisition boundary")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    code = "scripts/analysis/city_resale_provident_source.py"
    doc["code_sha256"][code] = sha256((ROOT / code).read_bytes()).hexdigest()
    cal, _ = sources(doc, books)
    data, stamp = model.sources(doc)
    results = {}
    for stage, g in read(doc, PANEL).items():
        if max(w["issued_on"] for w in g["windows"]) >= stamp[:10]:
            raise ValueError("review live fund data")
        z = results[stage] = study(g, cal, data, 0)
        z["delay"] = study(g, cal, data, 7)
        z["checks"].update(new_period=False, primary_source=False)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_provident"
    )
    out.update(
        post_hoc=True, independent_city_verified=False, first_fund_retrieval=stamp
    )
    return out


if __name__ == "__main__":
    run(build)
