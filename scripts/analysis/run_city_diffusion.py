"""Replay one fixed signal with distinct direction, warning and sizing gates."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_diffusion import project, score
from .city_diffusion_metrics import decision, summary
from .city_direction import records
from .city_size_fill import extend
from .city_transfer import PRIMARY, external
from .city_transfer_tables import GROUPS
from .run_city_equity import BASE, BASE_SHA
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_transfer import COMMON, CUTOFF, SOURCE, SOURCE_SHA
from .run_city_transfer_source import frozen

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DIFFUSION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3cb856a013f292dc041bd3d51499c8abead60e5aaa4487b92241eca9323d082b"


def study(base: dict, data: dict, sources: list[dict]) -> dict:
    primary = records(data["primary"], AS_OF)
    result: dict[str, dict] = {}
    for name, groups, n in (("primary", PRIMARY, 175), ("external", GROUPS, 156)):
        result[name] = {}
        if name == "primary":
            public = (
                calendar(primary, "publication_proxy"),
                extend(data, "publication_proxy"),
            )
            actual = calendar(primary, "retrieval"), extend(data, "retrieval")
        else:
            public = external(sources, "publication_proxy", CUTOFF)
            actual = external(sources, "retrieval", CUTOFF)
        for stage in STAGES:
            if base["retrieval"][name][stage] != {"windows": [], "accuracy": None}:
                raise ValueError("different actual-day baseline")
            rows = []
            for prior in base["publication_proxy"][name][stage]["windows"]:
                if project(actual, groups, stage, prior) is not None:
                    raise ValueError("unexpected historical retrieval coverage")
                call = project(public, groups, stage, prior)
                if call is None:
                    raise ValueError("lost a published origin")
                rows.append(score(call, prior))
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            common = [w for w in rows if w["origin"] >= str(COMMON)]
            if (len(rows), len(recent), len(common)) != (n, 70, 156):
                raise ValueError("unmatched diffusion calendar")
            result[name][stage] = {
                "windows": rows,
                "all": summary(rows),
                "recent": summary(recent),
            }
            if name == "primary":
                result[name][stage]["matched"] = summary(common)
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    _, data = frozen()
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    for name, digest in base["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_equity",
        "run_city_equity",
        "city_diffusion",
        "city_diffusion_metrics",
        "run_city_diffusion",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study(base, data, source["sources"])
    checks = {k: decision(v) for k, v in proxy.items()}
    return {
        "kind": "public_resale_size_diffusion_v1",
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
            for k in ("direction", "warning", "sizing")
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
    print(path, sha256(text.encode()).hexdigest(), result["passed"])


if __name__ == "__main__":
    main()
