"""Find necessary conditions for fixed-weight recombination of two frozen scores."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_anchorbound import collect, evaluate
from .run_city_regime import _verified
from .run_city_resale_turn import PARENT as REBASE
from .run_city_resale_twinanchor import panels

PARENT = "city-resale-anchorsplit-20261214-v1.json"
PARENT_SHA = "cb403ae2479011e47425d9b401a9b1c67d277be6c84f519cbc24c1a6a7e53973"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ANCHORBOUND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "82109cbee308eb0eb455592429c8e57cdfcf40ba294467edb95e17c089bcbcb7"


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    for f, h in parent["files"].items():
        _verified(ROOT / f, h)
    for f, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / f, h)
    base = json.loads(_verified(OUTPUT_ROOT / REBASE, parent["inputs"][REBASE]))
    files = {**parent["files"], PROTOCOL: PROTOCOL_SHA}
    for module in ("run_city_resale_anchorbound", "city_resale_anchorbound"):
        f = f"scripts/analysis/{module}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    cases = {}
    for tag, stage in parent["publication_proxy"].items():
        cities = {k: i for i, k in enumerate(stage["test"])}
        batch = panels(base["publication_proxy"], tag)
        for g in ("primary", "external", "sixteen"):
            for name, windows in (("all", batch[g]), ("recent", batch[g][-70:])):
                ref = stage["results"][g][name]
                cases[f"{g}/{tag}/{name}"] = collect(windows, stage, cities, ref), ref
    return {
        "kind": "city_resale_anchorbound_v1",
        "inputs": {**parent["inputs"], PARENT: PARENT_SHA},
        "files": files,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "oracle_only": True,
        "retrieval": parent["retrieval"],
        **evaluate(cases),
    }


if __name__ == "__main__":
    run(build)
