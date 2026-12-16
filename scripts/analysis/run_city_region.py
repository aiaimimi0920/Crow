"""Replay the same local safeguard, then isolate distance on new cities only."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_diffusion_source import panel as sensitivity_panel
from .city_region import PARTITIONS, original, project, score
from .city_region_metrics import decision, region_decision, summary
from .city_region_source import GROUPS, PROTOCOL, PROTOCOL_SHA, panel
from .city_size_fill import extend
from .city_transfer import external
from .run_city_diffusion_bounds import DATA
from .run_city_regime import _verified
from .run_city_transfer import CUTOFF, SOURCE, SOURCE_SHA
from .run_city_transfer_source import frozen

BASE = OUTPUT_ROOT / "city-lead-20261213-v1.json"
BASE_SHA = "ea2419fd6421d3556b21c38a2d2fd3921b552a2b09e1709817917a7b15843fec"
FRESH = OUTPUT_ROOT / "city-region-source-20261213-v1.json"
FRESH_SHA = "703a79159cd04ddef0acba1c76526f19d9c2153e7c56dc47cbd5617dde03ece4"


def evaluate(rows: list[dict], name: str) -> dict:
    recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
    if len(rows) != (175 if name == "primary" else 156) or len(recent) != 70:
        raise ValueError("different comparison calendar")
    is_new = name == "regional"
    result = {
        "windows": rows,
        "all": summary(rows, regional=is_new),
        "recent": summary(recent, regional=is_new),
    }
    if is_new:
        result["affected"] = [
            (w["origin"], g) for w in rows for g in w["incomplete_groups"]
        ]
    if name == "primary":
        result["matched"] = summary(rows[-156:])
    return result


def study(base: dict, sources: dict, new: list[dict]) -> dict:
    _, data = frozen()
    prior = base["publication_proxy"]
    panels = {
        "primary": extend(data, "publication_proxy"),
        "external": external(sources[SOURCE.name], "publication_proxy", CUTOFF)[1],
        "sensitivity": sensitivity_panel(
            sources[DATA.name], "publication_proxy", bounds=True
        )[1],
    }
    public, actual = panel(new, "publication_proxy"), panel(new, "retrieval")
    result: dict[str, dict] = {k: {} for k in (*panels, "regional")}
    for stage in ("initial", "revision"):
        for name, bands in panels.items():
            if base["retrieval"][name][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("prior retrieval clock changed")
            rows = [original(bands, w) for w in prior[name][stage]["windows"]]
            result[name][stage] = evaluate(rows, name)
        rows = []
        for expected in prior["external"][stage]["windows"]:
            origin = date.fromisoformat(expected["origin"])
            if project(actual, origin, stage) is not None:
                raise ValueError("unexpected regional retrieval")
            call = project(public, origin, stage)
            if not call:
                raise ValueError("regional origin absent")
            rows.append(score(public[0], call, expected))
        result["regional"][stage] = evaluate(rows, "regional")
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    fresh = json.loads(_verified(FRESH, FRESH_SHA))
    if (
        fresh["kind"] != "regional_resale_indices_v1"
        or fresh["groups"] != {k: list(v) for k, v in GROUPS.items()}
        or fresh["parent_sha256"] != SOURCE_SHA
        or fresh["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("different regional source")
    sources = {}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in (SOURCE.name, DATA.name):
            sources[name] = json.loads(raw)["sources"]
    code = base["code_sha256"].copy()
    code["scripts/analysis/city_region_source.py"] = fresh["extractor_sha256"]
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_region", "city_region_metrics", "run_city_region"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study(base, sources, fresh["sources"])
    checks = {k: decision(proxy[k]) for k in ("primary", "external", "regional")}
    geo = region_decision(proxy["regional"])
    return {
        "kind": "public_resale_geographic_placebo_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA, FRESH.name: FRESH_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {
            k: {stage: {"windows": [], "accuracy": None} for stage in values}
            for k, values in proxy.items()
        },
        "partitions": PARTITIONS,
        "new_gaps": fresh["gaps"],
        "publication_proxy": proxy,
        "checks": checks,
        "geography_checks": geo,
        "complete_replication_passed": not fresh["gaps"]
        and all(all(c.values()) for c in checks.values()),
        "geographic_advantage": all(geo.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(
        path,
        sha256(text.encode()).hexdigest(),
        result["checks"],
        result["geography_checks"],
    )


if __name__ == "__main__":
    main()
