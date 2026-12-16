"""Use the published monthly panel to replay peer timing without waiting."""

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
from .city_lead import project, score
from .city_lead_metrics import decision, summary
from .city_rolling import Clock
from .city_transfer import PRIMARY, external
from .city_transfer_tables import GROUPS
from .run_city_diffusion_bounds import DATA
from .run_city_precision import AS_OF
from .run_city_regime import _verified
from .run_city_transfer import CUTOFF, SOURCE
from .run_city_transfer_source import frozen

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LEAD_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0242084675e64bdd8d1f3a4f11522c4279a43f94c28a86a20b09ccd7fffbd2fe"
BASE = OUTPUT_ROOT / "city-propagation-20261213-v1.json"
BASE_SHA = "9aad15fb94f1e03df80576fab9f697fcdf72c8dcc28c4d0c14b7b2e9912a1ba7"


def study(base: dict, sources: dict) -> dict:
    _, data = frozen()
    raw = records(data["primary"], AS_OF)

    def clocks(clock: Clock):
        return {
            "primary": calendar(raw, clock),
            "external": external(sources[SOURCE.name], clock, CUTOFF)[0],
            "sensitivity": panel(sources[DATA.name], clock, bounds=True)[0],
        }

    public, actual = clocks("publication_proxy"), clocks("retrieval")
    result: dict[str, dict] = {}
    for name, groups in (
        ("primary", PRIMARY),
        ("external", GROUPS),
        ("sensitivity", SENSITIVITY),
    ):
        result[name] = {}
        for stage in ("initial", "revision"):
            rows = []
            for prior in base[name][stage]["windows"]:
                if project(actual[name], groups, stage, prior) is not None:
                    raise ValueError("unexpected historical retrieval")
                call = project(public[name], groups, stage, prior)
                if call is None:
                    raise ValueError("lost lead origin")
                rows.append(score(call, prior))
            ready = [w for w in rows if w["month_pairs"] >= 36]
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if (
                len(ready) != len(rows) - 34 + int(stage == "revision")
                or len(recent) != 70
            ):
                raise ValueError("lead history changed")
            result[name][stage] = {
                "windows": rows,
                "all": summary(rows),
                "ready": summary(ready),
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
        if name in (SOURCE.name, DATA.name):
            sources[name] = json.loads(raw)["sources"]
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in ("city_lead", "city_lead_metrics", "run_city_lead"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study(base["publication_proxy"], sources)
    checks = {k: decision(proxy[k]) for k in ("primary", "external")}
    return {
        "kind": "resale_direction_peer_lead_v1",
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
