"""One frozen direction receipt in; one new reversal research receipt out."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

import numpy as np

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_decay_stability,
    city_direction,
    city_direction_metrics,
    city_market,
    city_reversal,
    city_reversal_metrics,
    city_rolling,
)
from .city_direction import records
from .city_reversal import replay
from .city_reversal_metrics import selection, stability, summary
from .city_rolling import Bulletin, Clock
from .run_city_regime import _verified

PREVIOUS = OUTPUT_ROOT / "city-direction-20261212-v1.json"
PREVIOUS_SHA = "b91b53c8d4f1e8aeecbcf1ba4c58fa2c094b06b1d60c3c4eba070b7fad1231bd"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVERSAL_PROTOCOL_20261212.md"
PROTOCOL_SHA = "8ce8043d6a1c44b3ffabf9b64aabe5bea910c089b33a75e0e5f9c23aef22384b"
AS_OF = date(2026, 12, 12)


def compare(rows: list[Bulletin], frozen: dict, clock: Clock) -> dict:
    panels = {
        k: replay(rows, frozen[k]["windows"], clock) for k in ("day_12", "month_end")
    }
    common = set.intersection(
        *(
            {w["origin"][:7] for w in ws if w["status"] == "paired" and w["trained"]}
            for ws in panels.values()
        )
    )
    result = {}
    for key, ws in panels.items():
        subset = [w for w in ws if w["origin"][:7] in common]
        result[key] = {
            "windows": ws,
            "all": summary(ws),
            "reviewed": summary([w for w in ws if w["origin"][:7] >= "2013-08"]),
            "fitted": summary(subset),
            "fitted_origins": [w["origin"] for w in subset],
            "blocks": stability(subset) if subset else None,
        }
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    rows = records(prior["sources"], AS_OF)
    proxy = compare(rows, prior["publication_proxy"], "publication_proxy")
    strict = compare(rows, prior["retrieval"], "retrieval")
    now = replay(rows, [prior["forward"]], "retrieval")[0]
    if (
        now["origin"] != str(AS_OF)
        or now["status"] != "target_unavailable"
        or any(
            c["observed_pct"] is not None or c["observed_sign"] is not None
            for c in now["cities"].values()
        )
    ):
        raise ValueError("expected unscored current forward origin")
    programs = (
        __file__,
        city_reversal.__file__,
        city_reversal_metrics.__file__,
        city_direction.__file__,
        city_direction_metrics.__file__,
        city_market.__file__,
        city_rolling.__file__,
        city_decay_stability.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_six_month_reversal_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "previous_sha256": PREVIOUS_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "numpy_version": np.__version__,
        "draws": city_decay_stability.DRAWS,
        "seed": city_decay_stability.SEED,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "historical_vintage_verified": False,
        "limitations": [
            "Labels use fixed gaps reconstructed inside each visible vintage, not archival forecasts.",
            "Public-date replay is retrospective; overlapping horizons and cities are dependent.",
            "Leaving out one city's labels is a transfer diagnostic, not a fresh holdout.",
            "Ridge scores are not probabilities.",
        ],
        "retrieval": strict,
        "publication_proxy": proxy,
        "exploratory_decision": selection(proxy),
        "forward": {"clock": "retrieval", "accuracy": None, **now},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = build()
    data = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(data)
    print(target, sha256(data.encode()).hexdigest())
    print(result["exploratory_decision"])
    for k, g in result["publication_proxy"].items():
        print(k, result["retrieval"][k]["all"]["origin_counts"])
        for part in ("fitted", "reviewed", "all"):
            o = g[part]["overall"]
            print(
                part,
                o["n"],
                [(key, v["hits"], v["mae_pp"]) for key, v in o["scores"].items()],
            )


if __name__ == "__main__":
    main()
