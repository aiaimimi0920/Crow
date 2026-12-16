"""Roll published monthly price dynamics; score next release and final target apart."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_diffusion_source import GROUPS as SENSITIVITY
from .city_diffusion_source import panel
from .city_direction import records
from .city_propagation import project, score
from .city_propagation_metrics import decision, summary
from .city_rolling import Clock
from .city_transfer import PRIMARY, external
from .city_transfer_tables import GROUPS
from .run_city_diffusion_bounds import DATA, PRIOR
from .run_city_precision import AS_OF
from .run_city_regime import _verified
from .run_city_transfer import CUTOFF, SOURCE
from .run_city_transfer_source import frozen
from .run_city_triage import BOUNDS

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PROPAGATION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "2cca597fa0ab3bc3e3e13a46fd274bad8ca1324efc81c7c9e046912fdf8453dc"
BASE = OUTPUT_ROOT / "city-triage-20261213-v2.json"
BASE_SHA = "40467029d596a60613901b0d761afaa45a5c78ac79ea33e73f9818825cd17df2"


def study(inputs: dict, base: dict) -> dict:
    _, data = frozen()
    raw = records(data["primary"], AS_OF)
    control = {
        **inputs[PRIOR.name]["publication_proxy"],
        "sensitivity": inputs[BOUNDS.name]["publication_proxy"],
    }

    def clocks(clock: Clock):
        return {
            "primary": calendar(raw, clock),
            "external": external(inputs[SOURCE.name]["sources"], clock, CUTOFF)[0],
            "sensitivity": panel(inputs[DATA.name]["sources"], clock, bounds=True)[0],
        }

    public, actual = clocks("publication_proxy"), clocks("retrieval")
    result: dict[str, dict] = {}
    for name, groups in (
        ("primary", PRIMARY),
        ("external", GROUPS),
        ("sensitivity", SENSITIVITY),
    ):
        bounds = name == "sensitivity"
        result[name] = {}
        for stage in ("initial", "revision"):
            rows = []
            for prior, baseline in zip(
                control[name][stage]["windows"], base[name]["windows"], strict=True
            ):
                if (
                    project(actual[name], groups, stage, prior, bounds=bounds)
                    is not None
                ):
                    raise ValueError("unexpected true-day coverage")
                call = project(public[name], groups, stage, prior, bounds=bounds)
                if call is None or baseline["origin"] != call["origin"]:
                    raise ValueError("lost paired origin")
                if any(
                    c["forecast_pct"]["union"]
                    != baseline["cities"][k]["forecast_pct"][stage]
                    for k, c in call["cities"].items()
                ):
                    raise ValueError("different union control")
                rows.append(score(public[name], call, prior))
            fitted = [w for w in rows if w["fits"]]
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if (
                len(fitted) != len(rows) - 36 + int(stage == "revision")
                or len(recent) != 70
            ):
                raise ValueError("unexpected training calendar")
            result[name][stage] = {
                "windows": rows,
                "all": summary(rows),
                "fitted": summary(fitted),
                "recent": summary(recent),
            }
            if name == "primary":
                result[name][stage]["matched"] = summary(rows[-156:])
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    inputs = {}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in {p.name for p in (PRIOR, BOUNDS, DATA, SOURCE)}:
            inputs[name] = json.loads(raw)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_propagation",
        "city_propagation_metrics",
        "run_city_propagation",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study(inputs, base["publication_proxy"])
    checks = {k: decision(proxy[k]) for k in ("primary", "external")}
    return {
        "kind": "resale_group_monthly_propagation_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {
            k: {s: {"windows": [], "accuracy": None} for s in p}
            for k, p in proxy.items()
        },
        "publication_proxy": proxy,
        "checks": checks,
        "eligible_for_independent_study": {
            key: all(all(c[key].values()) for c in checks.values())
            for key in ("half_year", "one_month")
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
    print(path, sha256(text.encode()).hexdigest(), result["checks"])


if __name__ == "__main__":
    main()
