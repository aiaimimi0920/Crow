"""Reproduce the conditional participation experiment from checked local receipts."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_barometer_source import panel as northwest
from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import _local_day, records
from .city_exposure import evaluate
from .city_paired_study import decision
from .city_relative import GAP
from .city_timing_source import panel
from .city_transfer import external
from .run_city_regime import _verified
from .run_city_timing import SOURCE as COAST
from .run_city_turn_gate import AS_OF, CUTOFF, DATA, FRESH, PREVIOUS, REGIONAL, SOURCE

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_EXPOSURE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8e5a6b9c57bbc5a57da0a9f5959ace561e05607bb11149323594b5d63739b64a"
BASE = OUTPUT_ROOT / "city-timing-20261213-v1.json"
BASE_SHA = "f21f7c99bf69c1cff390fb75b61f5118c4864df90949a7972141f512149b3dfd"
FILES = {"primary": PREVIOUS, "external": SOURCE, "replication": FRESH, "fresh": COAST}


def inputs() -> tuple[dict, dict, dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    sources = {}
    wanted = {x.name for x in (DATA, REGIONAL, *FILES.values())}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            sources[name] = json.loads(raw)["sources"]
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_paired_study", "city_exposure", "run_city_exposure"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    return base, sources, code


def build() -> dict:
    base, sources, code = inputs()
    ref, actual = calendars(sources[DATA.name], sources[REGIONAL.name])
    coast, gaps, _ = panel(sources[COAST.name])
    if base["fresh_gaps"] != gaps or base["sensitivity_only"] != [
        "replication",
        "fresh",
    ]:
        raise ValueError("unmatched sensitivity panels")
    prices = {
        "primary": calendar(
            records(sources[PREVIOUS.name], AS_OF), "publication_proxy"
        ),
        "external": external(sources[SOURCE.name], "publication_proxy", CUTOFF)[0],
        "replication": northwest(sources[FRESH.name], "publication_proxy")[0],
        "fresh": coast[0],
    }
    first = {"reference": min(str(day) for day, _ in actual.values())}
    proxy: dict[str, dict] = {}
    for name, cal in prices.items():
        first[name] = min(
            str(_local_day(r["input_available_at"])) for r in sources[FILES[name].name]
        )
        proxy[name] = {}
        for stage in GAP:
            original = base["publication_proxy"][name][stage]
            if base["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(
                w["issued_on"] >= min(first[name], first["reference"])
                for w in original["windows"]
            ):
                raise ValueError("reassess actual availability")
            proxy[name][stage] = evaluate(cal, ref, original, stage, name == "primary")
    gates = {k: decision(p, "P", ("R", "D")) for k, p in proxy.items()}
    return {
        "kind": "resale_local_participation_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**base["inputs"], BASE.name: BASE_SHA},
        "code_sha256": code,
        "draws": DRAWS,
        "seed": SEED,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "first_retrieval": first,
        "retrieval": base["retrieval"],
        "sensitivity_only": base["sensitivity_only"],
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"], result["checks"])


if __name__ == "__main__":
    main()
