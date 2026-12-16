"""Replay a frozen initial triage policy against the first monthly update."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_decay_stability import DRAWS, SEED
from .city_diffusion_source import CITIES_NEW
from .city_transfer_tables import EXTERNAL
from .city_triage import replay
from .city_triage_metrics import decision, summary
from .run_city_diffusion_bounds import PRIOR, PRIOR_SHA
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TRIAGE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "7eec3fd6841e44877b88332f4ff9042bc586a29039f57557e93798901788f779"
BOUNDS = OUTPUT_ROOT / "city-diffusion-bounds-20261213-v1.json"
BOUNDS_SHA = "9e805d708a2f7a78b7ad2dd57142099f3c2b223a0b7a5c94ff96763e016a6ad4"
PANELS = {"primary": TRAIN_CITIES, "external": EXTERNAL, "sensitivity": CITIES_NEW}


def study(data: dict, groups: dict) -> dict:
    result: dict[str, dict] = {}
    for name, cities in groups.items():
        rows = replay(
            data[name], cities, primary=name == "primary", bounds=name == "sensitivity"
        )
        result[name] = {
            "windows": rows,
            "all": summary(rows),
            "recent": summary([w for w in rows if w["origin"][:7] >= "2020-07"]),
        }
        if name == "primary":
            result[name]["matched"] = summary(rows[-156:])
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    bounds = json.loads(_verified(BOUNDS, BOUNDS_SHA))
    for name, digest in bounds["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = bounds["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_triage", "city_triage_metrics", "run_city_triage"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    retrieval = {**prior["retrieval"], "sensitivity": bounds["retrieval"]}
    empty: dict = {
        k: {"windows": [], "accuracy": None} for k in ("initial", "revision")
    }
    if retrieval != dict.fromkeys(PANELS, empty) or bounds["complete_replication"]:
        raise ValueError("unexpected retrieval coverage or bounds status")
    data = {**prior["publication_proxy"], "sensitivity": bounds["publication_proxy"]}
    proxy = study(data, PANELS)
    checks = {k: decision(proxy[k]) for k in ("primary", "external")}
    return {
        "kind": "resale_initial_review_budget_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**bounds["inputs"], BOUNDS.name: BOUNDS_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {k: {"windows": [], "accuracy": None} for k in PANELS},
        "publication_proxy": proxy,
        "checks": checks,
        "eligible_for_independent_study": all(all(v.values()) for v in checks.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["checks"])


if __name__ == "__main__":
    main()
