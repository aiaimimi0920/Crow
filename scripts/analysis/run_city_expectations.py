"""Match the four-city ledger to next-quarter survey expectations, without backfill."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_complement import union
from .city_decay_stability import DRAWS, SEED
from .city_expectations import apply, decision, overview
from .city_expectations_source import PROTOCOL, PROTOCOL_SHA, QUARTERS
from .city_rolling import Clock
from .city_size_fill import extend
from .city_size_vote import replay
from .run_city_calibration import INPUTS
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_size_fill import FILL
from .run_city_size_vote import PRIOR, panels

PREVIOUS = OUTPUT_ROOT / "city-size-fill-20261213-v1.json"
PREVIOUS_SHA = "bf68bdadaa4383041612c8d73565825b5227e2efd13574288417695611117a96"
SURVEY = OUTPUT_ROOT / "city-expectations-source-20261213-v1.json"
SURVEY_SHA = "52970fb3a999c57c111cf86fb78360597bb6221f96f185f46ef9de58478deed4"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    source = json.loads(_verified(SURVEY, SURVEY_SHA))
    code = prior["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_expectations_source",
        "city_expectations",
        "run_city_expectations",
        "run_city_credit_source",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    if (
        source["extractor_sha256"]
        != code["scripts/analysis/city_expectations_source.py"]
        or source["protocol_sha256"] != PROTOCOL_SHA
        or tuple(s["quarter"] for s in source["sources"]) != QUARTERS
    ):
        raise ValueError("different survey source or calendar")
    surveys = {s["quarter"]: s for s in source["sources"]}
    hashes = prior["inputs"]
    sync = json.loads(_verified(PRIOR, hashes[PRIOR.name]))
    paths = {k: INPUTS[k][0] for k in ("primary", "early", "extra", "recent")}
    paths["fill"] = FILL
    data = {
        k: json.loads(_verified(p, hashes[p.name]))["sources"] for k, p in paths.items()
    }

    def study(clock: Clock) -> dict:
        main, _ = panels(data, clock)
        bands = extend(data, clock)
        frozen = prior[clock]
        days = {w["origin"] for w in frozen["sizes"][BANDS[0]]["initial"]["windows"]}
        out: dict[str, dict] = {}
        for stage in STAGES:
            previous = {
                b: [
                    w
                    for w in frozen["sizes"][b][stage]["windows"]
                    if w["origin"] in days
                ]
                for b in BANDS
            }
            ws = sync[clock]["aggregate"][stage]["windows"]
            regenerated = replay(main, bands, ws, previous)
            original = [union(w) for w in regenerated]
            if (
                len(ws) != (175 if clock == "publication_proxy" else 0)
                or original != frozen[stage]["windows"]
            ):
                raise ValueError("changed controls or market targets")
            rows = [apply(w, surveys, clock) for w in original]
            out[stage] = {
                "windows": rows,
                "all": overview(rows),
                "recent": overview([w for w in rows if w["origin"][:7] >= "2020-07"]),
            }
            for period in ("all", "recent"):
                old = frozen[stage][period]["overall"]
                now = out[stage][period]["overall"]
                if now["union"] != old["candidate"] or any(
                    now[k] != old[k] for k in ("initial", "pivot", "vote")
                ):
                    raise ValueError("changed comparator scores")
        return out

    proxy = study("publication_proxy")
    forward = apply(prior["forward"], surveys, "retrieval", forward=True)
    if (
        forward["survey"] is not None
        or forward["accuracy"] is not None
        or forward["origin"] != str(AS_OF)
    ):
        raise ValueError("new release leaked into prior forecast")
    return {
        "kind": "four_city_pbc_survey_veto_v1",
        "price_cutoff": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "inputs": {**hashes, PREVIOUS.name: PREVIOUS_SHA, SURVEY.name: SURVEY_SHA},
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "publication_proxy": proxy,
        "retrieval": study("retrieval"),
        "decision": decision(proxy),
        "forward": forward,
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
