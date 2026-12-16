"""Replay prespecified amendments separately from any actual forward record."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer_source import panel
from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_transfer import external
from .city_turn_gate import checks, project, score, summary
from .run_city_barometer import BASE as RELIABILITY
from .run_city_barometer_replication import BASE as BAROMETER
from .run_city_barometer_replication import FRESH
from .run_city_diffusion_bounds import DATA
from .run_city_precision import AS_OF, PREVIOUS
from .run_city_regime import _verified
from .run_city_region import FRESH as REGIONAL
from .run_city_transfer import CUTOFF, SOURCE

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TURN_GATE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "941213c86431023a99ff0167a3349ebd4fc25ec75988a7ce7b6d39e57170cca9"
BASE = OUTPUT_ROOT / "city-barometer-replication-20261213-v1.json"
BASE_SHA = "6ec1f466d0e232eedbf47cf805e9ec0531294ecb23618190f3923386b18fb685"
FILL = OUTPUT_ROOT / "city-size-fill-20261213-v1.json"


def inputs() -> tuple[dict, dict, dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    needed = {
        p.name
        for p in (BAROMETER, RELIABILITY, PREVIOUS, SOURCE, FRESH, DATA, REGIONAL, FILL)
    }
    data = {BASE.name: base}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in needed:
            data[name] = json.loads(raw)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_turn_gate", "run_city_turn_gate"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    return data, {**base["inputs"], BASE.name: BASE_SHA}, code


def build() -> dict:
    data, hashes, code = inputs()
    calendars = {
        "primary": calendar(
            records(data[PREVIOUS.name]["sources"], AS_OF), "publication_proxy"
        ),
        "external": external(data[SOURCE.name]["sources"], "publication_proxy", CUTOFF)[
            0
        ],
        "replication": panel(data[FRESH.name]["sources"], "publication_proxy")[0],
    }
    proxy: dict[str, dict] = {}
    actual = {}
    for name, cal in calendars.items():
        extra = name == "replication"
        base = data[BASE.name if extra else BAROMETER.name]
        prior = base["publication_proxy"] if extra else base["publication_proxy"][name]
        actual[name] = base["retrieval"] if extra else base["retrieval"][name]
        proxy[name] = {}
        for stage in ("initial", "revision"):
            if actual[name][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("unexpected true-day sample")
            rows = [
                score(cal, project(cal, w, stage), w) for w in prior[stage]["windows"]
            ]
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if len(rows) != (175 if name == "primary" else 156) or len(recent) != 70:
                raise ValueError("changed panel calendar")
            out: dict = {"windows": rows}
            for key, ws in (
                ("all", rows),
                ("recent", recent),
                ("matched", rows[-156:]),
            ):
                if key == "matched" and name != "primary":
                    continue
                stats = summary(ws)
                old = prior[stage][key]["scores"]
                if (
                    stats["scores"]["U"] != old["union"]
                    or stats["scores"]["F"] != old["candidate"]
                ):
                    raise ValueError("changed comparison")
                out[key] = stats
            proxy[name][stage] = out
    gates = {
        k: {rule: checks(p, rule) for rule in ("L", "Q")} for k, p in proxy.items()
    }
    return {
        "kind": "local_pace_and_probability_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": hashes,
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": actual,
        "publication_proxy": proxy,
        "sensitivity_only": ["replication"],
        "checks": gates,
        "passed": {
            r: all(all(gates[k][r].values()) for k in ("primary", "external"))
            for r in ("L", "Q")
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
