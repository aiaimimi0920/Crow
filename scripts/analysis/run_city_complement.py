"""Reproduce the v2 size ledger exactly before measuring complementarity."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_breadth_source import BANDS
from .city_complement import audit, union
from .city_complement_metrics import decision, summary
from .city_decay_stability import DRAWS, SEED
from .city_rolling import Clock
from .city_size_vote import replay
from .run_city_calibration import INPUTS
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_size_vote import PRIOR, PRIOR_SHA, panels
from .run_city_wuhan_demand import VOTE, VOTE_SHA

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_COMPLEMENT_PROTOCOL_20261212.md"
PROTOCOL_SHA = "3bce47b88a41c1e8949e18abfe2d5d7417cfcc7237e53e5711a9fcb3d1ac2d1a"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    vote = json.loads(_verified(VOTE, VOTE_SHA))
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    if vote["inputs"][PRIOR.name] != PRIOR_SHA:
        raise ValueError("unmatched prior")
    code = vote["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "run_city_complement",
        "city_complement",
        "city_complement_metrics",
        "run_city_precision",
        "run_city_regime",
        "run_city_wuhan_demand",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    data = {}
    hashes = {VOTE.name: VOTE_SHA, PRIOR.name: PRIOR_SHA}
    for k in ("primary", "extra", "early", "recent"):
        path, digest = INPUTS[k]
        if vote["inputs"][path.name] != digest:
            raise ValueError("changed price snapshot")
        data[k] = json.loads(_verified(path, digest))["sources"]
        hashes[path.name] = digest

    def study(clock: Clock) -> dict:
        prices, bands = panels(data, clock)
        proxy = clock == "publication_proxy"
        old = prior[clock]
        out: dict[str, dict] = {}
        for stage in STAGES:
            previous = {k: old["sizes"][k][stage]["windows"] for k in BANDS}
            control = old["aggregate"][stage]["windows"]
            original = vote[clock][stage]
            regenerated = replay(prices, bands, control, previous)
            if regenerated != original["windows"] or len(regenerated) != (
                175 if proxy else 0
            ):
                raise ValueError("changed original vote ledger")
            rows = [union(w) for w in regenerated]
            out[stage] = {
                "windows": rows,
                "all": summary(rows),
                "original": summary(
                    [w for w in rows if w["origin"][:7] >= "2012-01"], blocks=False
                ),
                "recent": summary([w for w in rows if w["origin"][:7] >= "2020-07"]),
            }
            for g in ("all", "recent"):
                new = out[stage][g]["overall"]
                ref = original[g]
                if (
                    new["initial"] != ref["overall"]["initial"]
                    or new["pivot"] != ref["controls"]["pivot"]
                    or new["vote"] != ref["overall"]["candidate"]
                ):
                    raise ValueError("unmatched comparator")
        out["calendar"] = {
            "market": audit(prices, vote[clock], AS_OF, bands),
            **{k: audit(bands[k], old["sizes"][k], AS_OF) for k in BANDS},
        }
        return out

    now = prior["forward"]
    actual = replay(
        *panels(data, "retrieval"), [now], {k: [] for k in BANDS}, forward=True
    )[0]
    if {**actual, "accuracy": None, "clock": "retrieval"} != vote["forward"] or actual[
        "origin"
    ] != str(AS_OF):
        raise ValueError("unmatched forward ledger")
    proxy = study("publication_proxy")
    return {
        "kind": "four_city_pivot_vote_union_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": hashes,
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "retrieval": study("retrieval"),
        "decision": decision(proxy),
        "forward": {
            **union(actual, forward=True),
            "clock": "retrieval",
            "accuracy": None,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
