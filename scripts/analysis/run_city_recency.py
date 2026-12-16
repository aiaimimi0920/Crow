"""Run one predeclared one-month half-life model on the verified four-city ledger."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import ROOT, safe_output

from .city_breadth_source import BANDS
from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_recency import decision, market, project, size
from .city_rolling import Clock
from .city_size_fill import extend
from .city_size_stability import align, joint
from .run_city_calibration import INPUTS
from .run_city_expectations import PREVIOUS, PREVIOUS_SHA
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_size_fill import FILL

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RECENCY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8182c29cd80f6d3cee18480f60432e67037996eceb99ab859eb8255d45addde1"


def study(data: dict, ref: dict, clock: Clock) -> dict:
    prices = calendar(records(data["primary"], AS_OF), clock)
    bands = extend(data, clock)
    out: dict[str, dict] = {}
    proxy = clock == "publication_proxy"
    days = {w["origin"] for w in ref["sizes"][BANDS[0]]["initial"]["windows"]}
    for stage in STAGES:
        old = ref[stage]
        rows = [project(prices, w) for w in old["windows"]]
        sizes = {
            b: [
                project(bands[b], w, band=True)
                for w in ref["sizes"][b][stage]["windows"]
                if w["origin"] in days
            ]
            for b in BANDS
        }
        panel = align(sizes)
        if (
            len(rows) != (175 if proxy else 0)
            or len(panel) != (156 if proxy else 0)
            or set(panel) != days
        ):
            raise ValueError("unexpected recency panel")
        report: dict = {
            "windows": rows,
            "all": market(rows),
            "recent": market([w for w in rows if w["origin"][:7] >= "2020-07"]),
            "bands": {
                k: {
                    "windows": v,
                    "all": size(v),
                    "recent": size([w for w in v if w["origin"][:7] >= "2020-07"]),
                }
                for k, v in sizes.items()
            },
            "size_all": joint(panel),
            "size_recent": joint(
                {d: v for d, v in panel.items() if d[:7] >= "2020-07"}
            ),
        }
        for g in ("all", "recent"):
            baseline = old[g]["overall"]
            group = report[g]
            size_group = report["size_" + g]
            current = group["overall"]
            if current["union"] != baseline["candidate"] or any(
                current[k] != baseline[k] for k in ("initial", "pivot", "vote")
            ):
                raise ValueError("different same-date market comparators")
            check = ref["vote"][stage]["size_" + g]["overall"]
            for key in ("initial", "pivot"):
                if size_group["overall"][key] != check[key]:
                    raise ValueError("different matched size scores")
        out[stage] = report
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    code = prior["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_recency",
        "run_city_recency",
        "city_expectations",
        "run_city_expectations",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    paths = {k: INPUTS[k][0] for k in ("primary", "early", "extra", "recent")}
    paths["fill"] = FILL
    hashes = {p.name: prior["inputs"][p.name] for p in paths.values()}
    data = {
        k: json.loads(_verified(p, hashes[p.name]))["sources"] for k, p in paths.items()
    }
    proxy = study(data, prior["publication_proxy"], "publication_proxy")
    return {
        "kind": "four_city_one_month_half_life_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**hashes, PREVIOUS.name: PREVIOUS_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "retrieval": study(data, prior["retrieval"], "retrieval"),
        "decision": decision(proxy),
        "unscored_reconstruction": project(
            calendar(records(data["primary"], AS_OF), "retrieval"),
            prior["forward"],
            forward=True,
        ),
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
