"""Check next-month replication of the resale turnover filter."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_close as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_resale_pulse import select
from .run_city_regime import _verified
from .run_city_resale_pulse import SOURCE as EARLY
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-crest-20261214-v1.json"
PARENT_SHA = "ea9301f60878a1cd7b62b4df1dd7b86dbf033a92b19ea3ebf9a9247f6d41d834"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CLOSE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f3abb9e3da244feaa841f032c172b63af324f1c61108acd57e39787532857024"


SOURCE = "docs/analysis/six-month/CITY_RESALE_CLOSE_SOURCES_20261214.json"
SOURCE_SHA = "42bc1670e2cc610417b74b69844a942acb040cacb0e67e4628642476ec6d6974"
PARSER = "scripts/analysis/city_resale_close_source.py"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    early = json.loads(_verified(ROOT / EARLY, doc["sources"][EARLY]))
    late = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))
    if early["catalogs"] != late["catalogs"]:
        raise ValueError("directory drift")
    data = (select(early), model.select(late))
    views = ((*books, *data), (*books[::-1], *data))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }

    for s, r in results.items():
        for key in ("results", "transfer"):
            for name, panel in r[key].items():
                base = doc["publication_proxy"][s][key][name]
                if any(
                    panel[q]["scores"]["D"] != base[q]["scores"]["B"]
                    for q in ("all", "recent")
                ):
                    raise ValueError("unmatched volume baseline")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_close")
    out["sources"][SOURCE] = SOURCE_SHA
    out["code_sha256"][PARSER] = sha256((ROOT / PARSER).read_bytes()).hexdigest()
    out["editions"] = {t: r["id"] for t, r in data[1].items()}
    return out


if __name__ == "__main__":
    run(build)
