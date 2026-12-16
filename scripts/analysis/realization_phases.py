"""Exploratory stability fix after v1: average every fixed six-month phase equally."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import pairwise
from math import expm1, log1p
from pathlib import Path
from statistics import mean, median

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES

from . import city_candidates, city_realization, city_rolling
from .city_rolling import HORIZON

V1 = OUTPUT_ROOT / "city-realization-20261212-v1.json"
V1_SHA = "7aa34e47b9409fec4b06d3afc9b4abd06506027aa557ab02b88ec33cf650072b"


def _cell(previous: list[list[dict]], city: str, original: dict) -> dict:
    fits = [city_realization.fit(group, city) for group in previous]
    # Insufficient phases contribute the 0.5 prior, not a renormalized vote.
    weight = mean(f["weight"] for f in fits)
    available = sum(f["sufficient"] for f in fits)
    active = available > 0 and original["status"] != "guarded_or_flat"
    old = original["scenario_pct"]
    estimate = (
        100 * expm1(weight * log1p(old["guard"] / 100)) if active else old["half_guard"]
    )
    target = original["observed_pct"]
    return {
        "phase_weights": [f["weight"] for f in fits],
        "phase_samples": [f["n"] for f in fits],
        "eligible_phases": available,
        "applied": active,
        "weight": weight,
        "v1_applied": original["status"] == "estimated",
        "v1_weight": original["weight"],
        "phased_pct": estimate,
        "observed_pct": target,
        "errors_pp": None
        if target is None
        else {
            "half_guard": abs(old["half_guard"] - target),
            "v1": abs(old["realization"] - target),
            "phased": abs(estimate - target),
        },
    }


def ensemble(windows: list[dict]) -> list[dict]:
    prior: list[dict] = []
    out: list[dict] = []
    for w in windows:
        if out and w["origin"] <= out[-1]["origin"]:
            raise ValueError("unsorted or duplicate origins")
        if "cities" not in w:
            out.append(dict(w))
            continue
        groups: list[list[dict]] = [[] for _ in range(HORIZON)]
        for old in prior:
            if old["mature_on"] <= w["origin"]:
                start = date.fromisoformat(old["origin"])
                groups[(start.month - 1) % HORIZON].append(old)
        out.append(
            {
                "origin": w["origin"],
                "target_month": w["target_month"],
                "status": w["status"],
                "phase_origins": [[p["origin"] for p in group] for group in groups],
                "cities": {c: _cell(groups, c, w["cities"][c]) for c in TRAIN_CITIES},
            }
        )
        if w["status"] == "paired":
            prior.append(w)
    return out


def _metrics(cells: list[dict]) -> dict:
    return {
        "n": len(cells),
        "mae_pp": {
            key: mean(c["errors_pp"][key] for c in cells) if cells else None
            for key in ("half_guard", "v1", "phased")
        },
    }


def _summary(windows: list[dict], cities: tuple[str, ...]) -> dict:
    rows = [
        w["cities"][city] for w in windows if w["status"] == "paired" for city in cities
    ]
    both = [c for c in rows if c["applied"] and c["v1_applied"]]
    jumps = []
    for prev, cur in pairwise(windows):
        if any(w["status"] != "paired" for w in (prev, cur)):
            continue
        a, b = (date.fromisoformat(w["origin"]) for w in (prev, cur))
        if 12 * (b.year - a.year) + b.month - a.month != 1:
            continue
        for city in cities:
            left, right = prev["cities"][city], cur["cities"][city]
            if all(c["applied"] and c["v1_applied"] for c in (left, right)):
                jumps.append(
                    {
                        key: abs(left[key] - right[key])
                        for key in ("weight", "v1_weight")
                    }
                )
    return {
        **_metrics(rows),
        "both_applied": _metrics(both),
        "phased_applied": _metrics([c for c in rows if c["applied"]]),
        "phased_only": _metrics(
            [c for c in rows if c["applied"] and not c["v1_applied"]]
        ),
        "consecutive_pairs": len(jumps),
        "median_abs_change": {
            k: median(j[k] for j in jumps) if jumps else None
            for k in ("v1_weight", "weight")
        },
        "max_abs_change": {
            k: max((j[k] for j in jumps), default=None) for k in ("v1_weight", "weight")
        },
    }


def _panel(source: list[dict]) -> dict:
    windows = ensemble(source)
    return {
        "overall": _summary(windows, TRAIN_CITIES),
        "by_city": {city: _summary(windows, (city,)) for city in TRAIN_CITIES},
        "windows": windows,
    }


def build() -> dict:
    raw = V1.read_bytes()
    if sha256(raw).hexdigest() != V1_SHA:
        raise ValueError("v1 receipt changed")
    old = json.loads(raw)
    for module in (city_realization, city_candidates, city_rolling, contracts):
        path = Path(module.__file__).resolve()
        name = path.relative_to(ROOT).as_posix()
        if sha256(path.read_bytes()).hexdigest() != old["code_sha256"][name]:
            raise ValueError(f"v1 estimator dependency changed: {name}")
    strict = old["retrieval"]["day_12"]["windows"]
    return {
        "kind": "city_realization_phases_diagnostic_v1",
        "exploratory_after_seeing_v1": True,
        "input_sha256": V1_SHA,
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "limitations": [
            "Retrospective publication masks do not establish original vintages.",
            "Phases share target months. They are not independent samples.",
            "Smaller weight jumps are not evidence of lower error.",
        ],
        "retrieval": {
            k: _panel(panel["windows"]) for k, panel in old["retrieval"].items()
        },
        "publication_proxy": {
            k: _panel(panel["windows"]) for k, panel in old["publication_proxy"].items()
        },
        "forward": {
            "clock": "retrieval",
            "accuracy": None,
            **ensemble([*strict, old["forward"]])[-1],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = build()
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode("utf-8")).hexdigest())
    for k, panel in result["publication_proxy"].items():
        print("proxy", k, panel["overall"])


if __name__ == "__main__":
    main()
