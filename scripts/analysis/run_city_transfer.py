"""Score the original panel separately from never-fitted external public indices."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_rolling import Clock
from .city_size_fill import extend
from .city_transfer import PRIMARY, Groups, Panel, external, match, replay
from .city_transfer_metrics import SCALES, decision, summary
from .city_transfer_tables import GROUPS
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_transfer_source import MONTHS, PRIOR, PRIOR_SHA, PROTOCOL_SHA, frozen

SOURCE = OUTPUT_ROOT / "city-transfer-source-20261213-v1.json"
SOURCE_SHA = "7065c2b97d6aaac6e386d63475f49052470149d56ed49ced6f277f0ea9303751"
CUTOFF = date(2026, 12, 13)
START = date(2011, 10, 12)
COMMON = date(2013, 5, 12)


def timing(ws: list[dict]) -> list[tuple]:
    return [
        tuple(
            w[k]
            for k in (
                "origin",
                "last_observation",
                "issued_on",
                "label_ready",
                "target_month",
            )
        )
        for w in ws
    ]


def evaluate(ws: list[dict], groups: Groups, primary: bool) -> dict:
    if not ws:
        return {"windows": [], "accuracy": None}
    report = {
        "windows": ws,
        "all": summary(ws, groups),
        "recent": summary([w for w in ws if w["origin"][:7] >= "2020-07"], groups),
    }
    if primary:
        report["matched"] = summary(
            [w for w in ws if w["origin"] >= str(COMMON)], groups
        )
    return report


def study(clock: Clock, data: dict, prior: dict, sources: list[dict]) -> dict:
    original: Panel = (
        calendar(records(data["primary"], AS_OF), clock),
        extend(data, clock),
    )
    outside = external(sources, clock, CUTOFF)
    proxy = clock == "publication_proxy"
    out: dict[str, dict] = {"primary": {}, "external": {}}
    for stage in STAGES:
        base = replay(original, PRIMARY, stage, START, 175, AS_OF)
        match(base, prior[clock][stage]["windows"])
        other = replay(outside, GROUPS, stage, COMMON, 156, CUTOFF)
        matched = [w for w in base if w["origin"] >= str(COMMON)]
        if (
            len(base) != (175 if proxy else 0)
            or len(other) != (156 if proxy else 0)
            or timing(matched) != timing(other)
            or any(not w["size_ready"] for w in matched + other)
        ):
            raise ValueError("unmatched transfer calendar")
        out["primary"][stage] = evaluate(base, PRIMARY, True)
        out["external"][stage] = evaluate(other, GROUPS, False)
    return out


def build() -> dict:
    prior, data = frozen()
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    if (
        source["previous_sha256"] != PRIOR_SHA
        or source["protocol_sha256"] != PROTOCOL_SHA
        or source["groups"] != {k: list(v) for k, v in GROUPS.items()}
        or tuple(r["observation_month"] for r in source["sources"]) != MONTHS
    ):
        raise ValueError("different external sample")
    code = source["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_market",
        "city_transfer",
        "city_transfer_metrics",
        "run_city_transfer",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study("publication_proxy", data, prior, source["sources"])
    panels = {k: decision(panel) for k, panel in proxy.items()}
    return {
        "kind": "public_resale_direction_and_magnitude_transfer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "primary_cutoff": str(AS_OF),
        "external_cutoff": str(CUTOFF),
        "inputs": {**prior["inputs"], PRIOR.name: PRIOR_SHA, SOURCE.name: SOURCE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": study("retrieval", data, prior, source["sources"]),
        "publication_proxy": proxy,
        "decision": {
            "panels": panels,
            "direction_passed": all(p["direction_passed"] for p in panels.values()),
            "stable_scales": {
                k: all(all(p["scale_checks"][k].values()) for p in panels.values())
                for k in SCALES
            },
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
