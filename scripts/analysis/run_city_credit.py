"""Combine day-masked credit with frozen resale forecasts. No future targets in the rule."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_credit import attach, estimate, schedule, signal
from .city_credit_metrics import evaluate, select
from .city_rolling import Clock
from .run_city_credit_source import MONTHS, PROTOCOL, PROTOCOL_SHA
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified

FROZEN = OUTPUT_ROOT / "city-pivot-20261212-v1.json"
FROZEN_SHA = "c0970e6fbd09bf38a7063dfec40861cbeef362b76e267c27ca7a42d1e9d7b570"
CREDIT = OUTPUT_ROOT / "pbc-household-20261212-v1.json"
CREDIT_SHA = "bb180be19e0ec3cbe4e77b8c49d87c3bff630e532e79de16aef3daa920c17a54"


def replay(prior: dict, credit: list[dict], clock: Clock) -> dict:
    cal = schedule(credit, AS_OF, clock)

    def matched(group: dict, *, aggregate: bool) -> dict:
        result = {}
        for stage in STAGES:
            rows = attach(group[stage]["windows"], cal)
            b = evaluate(rows, aggregate=aggregate)
            if b["all"]["overall"]["initial"] != group[stage]["overall"]["candidate"]:
                raise ValueError("different pivot baseline")
            if b["all"]["three_month"] != group[stage]["overall"]["initial"]:
                raise ValueError("different three-month score")
            result[stage] = b
        return result

    return {
        "aggregate": matched(prior["aggregate"], aggregate=True),
        "sizes": {k: matched(v, aggregate=False) for k, v in prior["sizes"].items()},
    }


def current(original: dict, credit: list[dict]) -> dict:
    if (
        original["clock"] != "retrieval"
        or date.fromisoformat(original["origin"]) != AS_OF
        or original["accuracy"] is not None
    ):
        raise ValueError("not a forward call")
    state = signal(schedule(credit, AS_OF, "retrieval"), AS_OF)
    cities = {}
    for k, c in original["cities"].items():
        f = c["forecast_pct"]
        cities[k] = estimate(f["initial"], f["resale_only"], state["sign"])
    return {
        **{
            k: original[k]
            for k in ("clock", "origin", "last_observation", "target_month", "accuracy")
        },
        "credit": state,
        "cities": cities,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(FROZEN, FROZEN_SHA))
    credit = json.loads(_verified(CREDIT, CREDIT_SHA))
    reports = credit["sources"]
    if (
        tuple(x["observation_month"] for x in reports) != MONTHS
        or credit["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("unexpected credit period or protocol")
    for key, name in (
        ("extractor", "city_credit_source"),
        ("collector", "run_city_credit_source"),
    ):
        _verified(ROOT / f"scripts/analysis/{name}.py", credit[key + "_sha256"])
    old = "city-confirm-20261212-v1.json"
    baseline = json.loads(_verified(OUTPUT_ROOT / old, prior["inputs"][old]))
    for k, v in baseline["code_sha256"].items():
        _verified(ROOT / k, v)
    proxy = replay(prior["publication_proxy"], reports, "publication_proxy")
    strict = replay(prior["retrieval"], reports, "retrieval")
    scripts = (
        "run_city_credit",
        "city_credit",
        "city_credit_metrics",
        "run_city_credit_source",
        "city_credit_source",
        "city_direction",
        "city_direction_metrics",
        "city_breadth_metrics",
        "city_reversal_metrics",
        "city_decay_stability",
    )
    return {
        "kind": "four_city_credit_veto_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "previous_sha256": FROZEN_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "credit_sha256": CREDIT_SHA,
        "code_sha256": {
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (f"scripts/analysis/{mod}.py" for mod in scripts)
        },
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": strict,
        "publication_proxy": proxy,
        "decision": select(proxy),
        "forward": current(baseline["forward"], reports),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = build()
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(target, sha256(payload.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
