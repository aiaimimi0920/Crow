"""Verify the frozen synchrony replay, test size stability and transfer to the city."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar, calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_rolling import Clock
from .city_size_stability import decision, evaluate
from .city_size_vote import replay
from .run_city_bridge import SEGMENTS
from .run_city_calibration import INPUTS
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SIZE_VOTE_PROTOCOL_20261212.md"
PROTOCOL_SHA = "03b08555db333690e71eadce9db9f74496ed47b9c0f8632c229607afea97a6b7"
PRIOR = OUTPUT_ROOT / "city-synchrony-20261212-v1.json"
PRIOR_SHA = "efbf2902eecfd817cef35049574c84218d4b840417a15a728959cceac0721498"


def panels(data: dict, clock: Clock) -> tuple[Calendar, dict[str, Calendar]]:
    main = calendar(records(data["primary"], AS_OF), clock)
    sizes = {
        band: calendar(
            [
                row
                for lo, hi in SEGMENTS
                for row in records(
                    [
                        {**s, "city_indices": s["bands"][band]}
                        for k in ("extra", "early", "recent")
                        for s in data[k]
                        if lo <= s["observation_month"] <= hi
                    ],
                    AS_OF,
                )
            ],
            clock,
        )
        for band in BANDS
    }
    return main, sizes


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    for name, digest in prior["code_sha256"].items():
        _verified(ROOT / name, digest)
    hashes = {PRIOR.name: PRIOR_SHA}
    data = {}
    for k in ("primary", "extra", "early", "recent"):
        path, digest = INPUTS[k]
        if prior["inputs"][path.name] != digest:
            raise ValueError("unmatched price snapshot")
        data[k] = json.loads(_verified(path, digest))["sources"]
        hashes[path.name] = digest

    def study(clock: Clock) -> dict:
        main, bands = panels(data, clock)
        out = {}
        ref = prior[clock]
        n = 175 if clock == "publication_proxy" else 0
        for stage in STAGES:
            control = ref["aggregate"][stage]
            old = {k: ref["sizes"][k][stage]["windows"] for k in BANDS}
            if len(control["windows"]) != n or any(
                len(ws) != (140 if n else 0) for ws in old.values()
            ):
                raise ValueError("unexpected market or band sample")
            rows = replay(main, bands, control["windows"], old)
            report = evaluate(rows, old)
            for key in ("all", "recent"):
                base = control[key]["overall"]
                if (
                    report[key]["overall"]["initial"] != base["initial"]
                    or report[key]["controls"]["market_sync"] != base["candidate"]
                    or report[key]["controls"]["pivot"] != control[key]["pivot"]
                ):
                    raise ValueError("synchrony control scores changed")
            out[stage] = report
        return out

    now = prior["forward"]
    if (
        now["origin"] != str(AS_OF)
        or now["clock"] != "retrieval"
        or now["accuracy"] is not None
    ):
        raise ValueError("expected actual unscored origin")
    current = replay(
        *panels(data, "retrieval"), [now], {k: [] for k in BANDS}, forward=True
    )[0]
    proxy = study("publication_proxy")
    scripts = ("run_city_size_vote", "city_size_stability", "city_size_vote")
    return {
        "kind": "four_city_joint_sizes_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": hashes,
        "code_sha256": {
            **prior["code_sha256"],
            **{
                name: sha256((ROOT / name).read_bytes()).hexdigest()
                for name in (f"scripts/analysis/{s}.py" for s in scripts)
            },
        },
        "numpy_version": np.__version__,
        "seed": SEED,
        "draws": DRAWS,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "retrieval": study("retrieval"),
        "decision": decision(proxy),
        "forward": {**current, "accuracy": None, "clock": "retrieval"},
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
