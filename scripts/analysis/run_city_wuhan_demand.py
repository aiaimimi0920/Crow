"""Replay the frozen local housing demand rule on the existing four-city calendar."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_decay_stability import DRAWS, SEED
from .city_rolling import Clock
from .city_wuhan_demand import releases, replay
from .city_wuhan_metrics import decision, evaluate
from .city_wuhan_source import PRESENT, PROTOCOL, PROTOCOL_SHA
from .run_city_calibration import INPUTS
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_size_vote import PRIOR, PRIOR_SHA, panels

VOTE = OUTPUT_ROOT / "city-size-vote-20261212-v2.json"
VOTE_SHA = "3379474656a4fc4d8465a2b7049e62dbe70b7565354536905df50e983417a0e7"
SALES = OUTPUT_ROOT / "wuhan-new-housing-20261212-v1.json"
SALES_SHA = "186705a5524c51ace1005732045acc4529529e7344ae0d2ab3d68dc4b30edccf"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    vote = json.loads(_verified(VOTE, VOTE_SHA))
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    sales = json.loads(_verified(SALES, SALES_SHA))
    if (
        vote["inputs"][PRIOR.name] != PRIOR_SHA
        or sales["protocol_sha256"] != PROTOCOL_SHA
        or tuple(r["observation_month"] for r in sales["sources"]) != PRESENT
    ):
        raise ValueError("unmatched prior or demand snapshots")
    code = {
        **vote["code_sha256"],
        "scripts/analysis/city_wuhan_source.py": sales["extractor_sha256"],
    }
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "run_city_wuhan_demand",
        "city_wuhan_demand",
        "city_wuhan_metrics",
        "run_city_precision",
        "market_release_2026",
        "run_city_regime",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()

    data = {}
    hashes = {VOTE.name: VOTE_SHA, PRIOR.name: PRIOR_SHA, SALES.name: SALES_SHA}
    for key in ("primary", "extra", "early", "recent"):
        path, digest = INPUTS[key]
        if vote["inputs"][path.name] != digest:
            raise ValueError("unmatched price snapshot")
        data[key] = json.loads(_verified(path, digest))["sources"]
        hashes[path.name] = digest

    def study(clock: Clock) -> dict:
        main, sizes = panels(data, clock)
        volume = releases(sales["sources"], clock, AS_OF)
        proxy = clock == "publication_proxy"

        def panel(cal: Calendar, ref: dict, aggregate: bool) -> dict:
            n = (175 if aggregate else 140) if proxy else 0
            if not proxy and min(d for d, _ in cal.values()) != AS_OF:
                raise ValueError("strict history requires a new eligibility audit")
            out = {}
            for stage in STAGES:
                frozen = ref[stage]
                old = frozen["windows"]
                if len(old) != n or len({w["origin"] for w in old}) != n:
                    raise ValueError("unexpected frozen calendar")
                ws = [replay(cal, volume, w, stage, AS_OF) for w in old]
                summary = evaluate(ws, aggregate=aggregate)
                for group in ("all", "recent"):
                    baseline = frozen[group]["overall"]["initial"]
                    if summary[group]["overall"]["initial"] != baseline:
                        raise ValueError("changed baseline scores")
                out[stage] = summary
            return out

        return {
            "aggregate": panel(main, vote[clock], True),
            "sizes": {
                k: panel(sizes[k], prior[clock]["sizes"][k], False) for k in BANDS
            },
        }

    now = vote["forward"]
    if now["clock"] != "retrieval" or now["accuracy"] is not None:
        raise ValueError("expected an unscored retrieval origin")
    current = replay(
        panels(data, "retrieval")[0],
        releases(sales["sources"], "retrieval", AS_OF),
        now,
        "forward",
        AS_OF,
    )
    proxy = study("publication_proxy")
    return {
        "kind": "wuhan_local_new_housing_demand_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": hashes,
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "retrieval": study("retrieval"),
        "decision": decision(proxy),
        "forward": {**current, "clock": "retrieval", "accuracy": None},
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
