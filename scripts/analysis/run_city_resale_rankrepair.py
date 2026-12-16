"""Verify the frozen rank study, then produce a narrowly scoped erratum."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_rankrepair import repair
from .run_city_regime import _verified
from .run_city_resale_alarmrank import build as original
from .run_city_resale_trail import receipt

PARENT = "city-resale-alarmrank-20261216-v1.json"
PARENT_SHA = "ad1e4e2fa202fe2cba585cb57011aa2d54fc915e85fd2bf00e3ba1d70158031a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RANKREPAIR_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ddb6eb8276c9eb5938af0421effcca3cbf3cf6c68a6ca25fa004ca6c3a069144"


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    if json.loads(json.dumps(original(), allow_nan=False)) != doc:
        raise ValueError("original rank replay drifted")
    results = doc["publication_proxy"]
    changes = repair(results)
    if len(changes) != 42:
        raise ValueError("unexpected erratum scope")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rankrepair"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        first_print=doc["first_print"],
        corrections=changes,
    )
    return out


if __name__ == "__main__":
    run(build)
