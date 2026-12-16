"""Audit the historical predictive content of a warning, not a live forecast."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_diffusion import diffusion
from .city_diffusion_source import GROUPS as SENSITIVITY
from .city_direction import direction
from .city_region_source import GROUPS as REGIONAL
from .city_region_source import panel
from .city_reliability import replay
from .city_reliability_metrics import decision, summary
from .city_transfer import PRIMARY, Panel
from .city_transfer_tables import GROUPS
from .run_city_regime import _verified
from .run_city_region import FRESH

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RELIABILITY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "5b5e8d6f6cdde28c7b89bd76fba1cd0a709f8460090efe524f3f0968ac779ad6"
BASE = OUTPUT_ROOT / "city-region-20261213-v1.json"
BASE_SHA = "1773f9ae2574345a5fd87ddae22eb1e14c6b58fb53b95eac70615da62ade4b6e"
PREVIOUS = OUTPUT_ROOT / "city-propagation-20261213-v1.json"
PANELS = {
    "primary": PRIMARY,
    "external": GROUPS,
    "sensitivity": SENSITIVITY,
    "regional": REGIONAL,
}


def recovered(w: dict, old: dict) -> dict:
    if any(
        w[k] != old[k]
        for k in ("origin", "issued_on", "visible_through", "label_ready")
    ):
        raise ValueError("misaligned warning release")
    flags = {}
    for k, c in w["cities"].items():
        original = old["cities"][k]
        if c["forecast_pct"]["union"] != original["forecast_pct"]["union"]:
            raise ValueError("changed warning direction")
        flags[k] = original["warning"]
    return flags


def regional(w: dict, data: Panel) -> dict:
    at = date.fromisoformat(w["issued_on"])
    last = date.fromisoformat(w["visible_through"] + "-01")
    flags: dict[str, bool | None] = {}
    for group, cities in REGIONAL.items():
        for k in cities:
            u = w["cities"][k]["forecast_pct"]["union"]
            if group in w["incomplete_groups"] or not direction(u):
                flags[k] = None
                continue
            net = diffusion(data[1], last, at, k)
            if net is None:
                raise ValueError("missing regional warning data")
            flags[k] = net * direction(u) <= 7
    return flags


def study(base: dict, prior: dict, data: Panel) -> dict:
    result: dict[str, dict] = {}
    for name, groups in PANELS.items():
        result[name] = {}
        for stage in ("initial", "revision"):
            if base["retrieval"][name][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("unexpected true-day outcomes")
            windows = base["publication_proxy"][name][stage]["windows"]
            if name == "regional":
                flags = [regional(w, data) for w in windows]
            else:
                old = prior["publication_proxy"][name][stage]["windows"]
                flags = [recovered(w, v) for w, v in zip(windows, old, strict=True)]
            rows = replay(windows, groups, flags, stage)
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if len(rows) != (175 if name == "primary" else 156) or len(recent) != 70:
                raise ValueError("changed reliability calendar")
            result[name][stage] = {
                "windows": rows,
                "all": summary(rows),
                "recent": summary(recent),
            }
            if name == "primary":
                result[name][stage]["matched"] = summary(rows[-156:])
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    sources = {}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in (PREVIOUS.name, FRESH.name):
            sources[name] = json.loads(raw)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_reliability",
        "city_reliability_metrics",
        "run_city_reliability",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    data = panel(sources[FRESH.name]["sources"], "publication_proxy")
    proxy = study(base, sources[PREVIOUS.name], data)
    checks = {k: decision(proxy[k]) for k in ("primary", "external")}
    return {
        "kind": "resale_delayed_reliability_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": base["retrieval"],
        "publication_proxy": proxy,
        "checks": checks,
        "passed": {
            k: all(all(c[k].values()) for c in checks.values())
            for k in ("ranking", "increment", "direction")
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
