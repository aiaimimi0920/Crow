"""Rebuild unchanged four-city baselines, then test one new-home confirmation rule."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from inspect import getfile
from pathlib import Path

from src.analysis.six_month import city_reference, contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_breadth_metrics,
    city_confirm,
    city_confirm_source,
    city_decay_stability,
    city_direction,
    city_direction_metrics,
    city_market,
    city_precision_source,
    city_regime,
    city_reversal_metrics,
    city_rolling,
)
from .city_breadth_source import PREVIOUS, PREVIOUS_SHA
from .city_confirm import attach, breakdown, gates, paired_months
from .city_confirm_source import PERIODS, PROTOCOL, PROTOCOL_SHA
from .city_direction import records, windows
from .city_rolling import Bulletin, Clock
from .run_city_regime import _verified

AS_OF = date(2026, 12, 12)
PRIMARY = OUTPUT_ROOT / "nbs-new-homes-20261212-v1.json"
PRIMARY_SHA = "1ab5788ac64605238a2d0cbd2de96806e1247d9d8856bac6a531a28bc0c9b6c1"


def _code() -> dict[str, str]:
    files = [
        Path(getfile(x))
        for x in (
            city_reference,
            contracts,
            city_breadth_metrics,
            city_confirm,
            city_confirm_source,
            city_decay_stability,
            city_direction,
            city_direction_metrics,
            city_market,
            city_precision_source,
            city_regime,
            city_reversal_metrics,
            city_rolling,
        )
    ]
    return {
        p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in (Path(__file__), *files)
    }


def schedule(
    prior: dict, rows: list[Bulletin], new: list[Bulletin], clock: Clock
) -> dict:
    output = {}
    for key, d in (("day_12", 12), ("month_end", None)):
        original = windows(rows, AS_OF, clock, d)
        if prior[clock][key]["windows"] != original:
            raise ValueError("baseline or target changed")
        output[key] = attach(original, rows, new, clock)
    shared = paired_months(output["day_12"], output["month_end"])
    return {
        "common_months": sorted(shared),
        **{k: breakdown(v, shared) for k, v in output.items()},
    }


def evaluate() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    primary = json.loads(_verified(PRIMARY, PRIMARY_SHA))
    code = _code()
    if (
        primary["previous_sha256"] != PREVIOUS_SHA
        or primary["protocol_sha256"] != PROTOCOL_SHA
        or primary["extractor_sha256"]
        != code["scripts/analysis/city_confirm_source.py"]
    ):
        raise ValueError("source provenance changed")
    rows = records(prior["sources"], AS_OF)
    new = []
    for a, b in PERIODS:
        group = [s for s in primary["sources"] if a <= s["observation_month"] <= b]
        if (
            not group
            or group[0]["observation_month"] != a
            or group[-1]["observation_month"] != b
        ):
            raise ValueError("missing new-home period")
        new.extend(records(group, AS_OF))
    if len(new) != len(primary["sources"]):
        raise ValueError("extra months")
    strict = schedule(prior, rows, new, "retrieval")
    proxy = schedule(prior, rows, new, "publication_proxy")
    today = windows(rows, AS_OF, "retrieval", AS_OF.day, forward=True)
    if {"clock": "retrieval", "accuracy": None, **today[0]} != prior["forward"]:
        raise ValueError("different initial call")
    forward = attach(today, rows, new, "retrieval")[0]
    return {
        "kind": "city_resale_confirmation_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "code_sha256": code,
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "primary_sha256": PRIMARY_SHA,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "retrieval": strict,
        "publication_proxy": proxy,
        "decision": gates(proxy["day_12"], proxy["month_end"]),
        "forward": {"clock": "retrieval", "accuracy": None, **forward},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    target = safe_output(parser.parse_args().output)
    result = evaluate()
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with target.open("x", encoding="utf-8", newline="\n") as out:
        out.write(payload)
    print(target, sha256(payload.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
