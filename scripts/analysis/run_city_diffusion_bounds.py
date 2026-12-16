"""Sensitive to a single non-trade? Compare F with U without filling the gap."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_diffusion_bounds import replay
from .city_diffusion_limits import decision, summarize
from .city_diffusion_source import (
    BOUNDS,
    BOUNDS_SHA,
    GROUPS,
    PROTOCOL,
    PROTOCOL_SHA,
    panel,
)
from .run_city_regime import _verified
from .run_city_transfer import SOURCE_SHA

PRIOR = OUTPUT_ROOT / "city-diffusion-20261213-v1.json"
PRIOR_SHA = "87bd7b6b9575ddafcbbdabbf4fae20e373e3a3ffb3b7c34ae7a473bac2eaae5b"
DATA = OUTPUT_ROOT / "city-diffusion-gap-source-20261213-v1.json"
DATA_SHA = "3912995fcb9539bd852035ce682125eec0eb8ad4ff7932dc25323c929b3b90a1"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    _verified(BOUNDS, BOUNDS_SHA)
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    data = json.loads(_verified(DATA, DATA_SHA))
    for name, digest in prior["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = prior["code_sha256"].copy()
    code["scripts/analysis/city_diffusion_source.py"] = data["extractor_sha256"]
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    if (
        data["kind"] != "diffusion_gap_bounds_source_v1"
        or data["groups"] != {k: list(v) for k, v in GROUPS.items()}
        or data["protocol_sha256"] != PROTOCOL_SHA
        or data["bounds_protocol_sha256"] != BOUNDS_SHA
        or data["parent_sha256"] != SOURCE_SHA
    ):
        raise ValueError("changed bounds input")
    for module in (
        "city_diffusion_bounds",
        "city_diffusion_limits",
        "run_city_diffusion_bounds",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    public = panel(data["sources"], "publication_proxy", bounds=True)
    actual = panel(data["sources"], "retrieval", bounds=True)
    proxy = {}
    for stage in ("initial", "revision"):
        calendar = prior["publication_proxy"]["external"][stage]["windows"]
        rows = replay(public, actual, stage, calendar)
        recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
        uncertain = [
            (w["origin"], k)
            for w in rows
            for k, c in w["cities"].items()
            if len(c["states"]) > 1
        ]
        expected = [("2013-05-12", "合肥")]
        if stage == "initial":
            expected.append(("2013-06-12", "合肥"))
        if len(rows) != 156 or len(recent) != 70 or uncertain != expected:
            raise ValueError("unexpected bounds calendar or dependencies")
        proxy[stage] = {
            "windows": rows,
            "all": summarize(rows),
            "recent": summarize(recent),
            "uncertain_inputs": uncertain,
        }
    return {
        "kind": "resale_diffusion_nontrade_sensitivity_v1",
        "complete_replication": False,
        "protocol_sha256": PROTOCOL_SHA,
        "bounds_protocol_sha256": BOUNDS_SHA,
        "inputs": {**prior["inputs"], PRIOR.name: PRIOR_SHA, DATA.name: DATA_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {k: {"windows": [], "accuracy": None} for k in proxy},
        "publication_proxy": proxy,
        "sensitivity": decision(proxy["revision"]),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["sensitivity"])


if __name__ == "__main__":
    main()
