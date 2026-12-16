"""Test a separate sixteen-city market reference on two locked target panels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES

from .city_barometer import BASKET, calendars, replay
from .city_barometer_metrics import decision, summary
from .city_decay_stability import DRAWS, SEED
from .city_transfer_tables import EXTERNAL
from .run_city_diffusion_bounds import DATA
from .run_city_regime import _verified
from .run_city_region import FRESH
from .run_city_reliability import PROTOCOL as PREVIOUS_PROTOCOL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BAROMETER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "40d13ca572c191e9678fc3da2fc2172dd23596e92f71e27130c360043590697c"
BASE = OUTPUT_ROOT / "city-reliability-20261213-v1.json"
BASE_SHA = "997a898a5ad3d406e0facfc040b6c77a07b6eca07c88d1ebb80975694390c246"
PANELS = {"primary": TRAIN_CITIES, "external": EXTERNAL}


def study(base: dict, sources: dict) -> dict:
    public, actual = calendars(sources[DATA.name], sources[FRESH.name])
    if len(public) != 166:
        raise ValueError("reference calendar changed")
    result: dict[str, dict] = {}
    for name, cities in PANELS.items():
        result[name] = {}
        for stage in ("initial", "revision"):
            if base["retrieval"][name][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("target retrieval clock changed")
            prior = base["publication_proxy"][name][stage]
            rows = replay(prior["windows"], stage, cities, public, actual)
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if len(rows) != (175 if name == "primary" else 156) or len(recent) != 70:
                raise ValueError("changed target calendar")
            periods = {"all": rows, "recent": recent}
            if name == "primary":
                periods["matched"] = rows[-156:]
            out = {}
            for key, subset in periods.items():
                metrics = summary(subset)
                if metrics["scores"]["union"] != prior[key]["scores"]["union"]:
                    raise ValueError("original baseline changed")
                out[key] = metrics
            result[name][stage] = {"windows": rows, **out}
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    _verified(PREVIOUS_PROTOCOL, base["protocol_sha256"])
    sources = {}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in (DATA.name, FRESH.name):
            sources[name] = json.loads(raw)["sources"]
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_barometer", "city_barometer_metrics", "run_city_barometer"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study(base, sources)
    checks = {k: decision(proxy[k]) for k in PANELS}
    return {
        "kind": "disjoint_resale_barometer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "reference": BASKET,
        "retrieval": {k: base["retrieval"][k] for k in PANELS},
        "publication_proxy": proxy,
        "checks": checks,
        "passed": {
            k: all(all(c[k].values()) for c in checks.values())
            for k in ("direction", "probability")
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
    print(path, sha256(text.encode()).hexdigest(), result["passed"], result["checks"])


if __name__ == "__main__":
    main()
