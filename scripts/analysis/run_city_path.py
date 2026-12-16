"""Replay locked-endpoint paths on disjoint, hash-pinned four-city cohorts."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from statistics import mean

from src.analysis.six_month import city_reference, contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_candidates,
    city_decay,
    city_decay_stability,
    city_market,
    city_path,
    city_path_history,
    city_regime,
    city_rolling,
)
from .city_legacy import BEIJING
from .city_path import decision, delta, project, summarize
from .city_rolling import HORIZON, Bulletin, Clock, replay
from .run_city_regime import _verified

PREVIOUS = OUTPUT_ROOT / "city-decay-20261212-v1.json"
PREVIOUS_SHA = "b535da2ff28f4f509aeb65a6cdcb16588b78005da1e12abe1138a48b3ebfd39d"
EARLY = OUTPUT_ROOT / "nbs-history-201106-201212-v1.json"
EARLY_SHA = "6b68da5e6f6b760d2d29687c46b0f333581e3e034e4fefede58e81b16b787cac"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PATH_PROTOCOL_20261212.md"
PROTOCOL_SHA = "6e346f0b11cbf5c15da6c769734f39f05d973eba0d4bb91d9f4c42183bce9dae"
AS_OF = date(2026, 12, 12)


def new_records(sources: list[dict]) -> list[Bulletin]:
    if [r["observation_month"] for r in sources] != list(city_path_history.SOURCES):
        raise ValueError("unexpected historical cohort")
    records = []
    for i, r in enumerate(sources):
        month = date.fromisoformat(r["observation_month"] + "-01")
        stamp = datetime.fromisoformat(r["input_available_at"])
        if stamp.tzinfo is None or month != contracts.add_months(date(2011, 6, 1), i):
            raise ValueError("unverified availability or nonconsecutive history")
        retrieved = stamp.astimezone(BEIJING).date()
        if retrieved > AS_OF:
            raise ValueError("future input")
        records.append(
            Bulletin(
                city_market.Release(month, retrieved, r["city_indices"], False),
                date.fromisoformat(r["public_by_day"]),
            )
        )
    return records


def early_windows(records: list[Bulletin], clock: Clock, day: int | None) -> list[dict]:
    first = contracts.add_months(
        records[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    last = contracts.add_months(records[-1].release.month, -HORIZON)
    if first > last:
        return []
    panel = replay(records, first, last, AS_OF, clock=clock, day=day)
    return city_decay.expand(records, city_regime.classify(records, panel))


def sensitivity(windows: list[dict]) -> dict:
    # Each index corresponds to one calendar month, with the four cities together.
    if len(windows) < 24 or any(w["status"] != "paired" for w in windows):
        raise ValueError("expected complete reviewed cohort")
    first = date.fromisoformat(windows[0]["origin"]).replace(day=1)
    if any(
        w["origin"][:7] != str(contracts.add_months(first, i))[:7]
        for i, w in enumerate(windows)
    ):
        raise ValueError("nonconsecutive block input")
    series = {
        "vs_" + k: [mean(delta(c, k) for c in w["cities"].values()) for w in windows]
        for k in ("half_guard", "front_all", "normalized_decay")
    }
    return {size: city_decay_stability.blocks(series, size) for size in (12, 24)}


def panel(windows: list[dict], *, resample: bool = False) -> dict:
    paths = [project(w) for w in windows]
    return {
        **summarize(paths),
        "blocks": sensitivity(paths) if resample else None,
        "windows": paths,
    }


def compare(records: list[Bulletin], previous: dict, clock: Clock) -> dict:
    early = {}
    reviewed = {}
    for key, day in (("day_12", 12), ("month_end", None)):
        early[key] = panel(early_windows(records, clock, day))
        old = previous[clock][key]["windows"]
        reviewed[key] = panel(old, resample=clock == "publication_proxy")
    return {"earlier_only": early, "reviewed": reviewed}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    sources = json.loads(_verified(EARLY, EARLY_SHA))
    previous = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    records = new_records(sources)
    proxy = compare(records, previous, "publication_proxy")
    strict = compare(records, previous, "retrieval")
    now = previous["forward"]
    if (
        now["clock"] != "retrieval"
        or now["origin"] != str(AS_OF)
        or now["status"] != "target_unavailable"
    ):
        raise ValueError("expected frozen unscored forward scenario")
    programs = (
        __file__,
        city_path.__file__,
        city_path_history.__file__,
        city_decay_stability.__file__,
        city_decay.__file__,
        city_regime.__file__,
        city_market.__file__,
        city_candidates.__file__,
        city_rolling.__file__,
        contracts.__file__,
        city_reference.__file__,
    )
    return {
        "kind": "city_locked_endpoint_path_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": PREVIOUS_SHA,
        "early_sha256": EARLY_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "sources": [*sources, *previous["sources"]],
        "cutoff_age": city_path.AGE_CUTOFF,
        "block_draws": city_decay_stability.DRAWS,
        "seed": city_decay_stability.SEED,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "historical_vintage_verified": False,
        "limitations": [
            "The age cutoff was chosen on the reviewed cohort, not the new early period.",
            "Public-day masks are retrospective. Monthly targets overlap; cities are correlated.",
            "Resampled block percentiles are descriptive, not calibrated confidence intervals.",
            "All paths share the fixed endpoint and cannot improve its accuracy.",
        ],
        "retrieval": strict,
        "publication_proxy": proxy,
        "exploratory_decision": decision(proxy["reviewed"], proxy["earlier_only"]),
        "forward": project(now),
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
    for name, pair in result["publication_proxy"].items():
        for key, p in pair.items():
            print(
                name, key, p["overall"], result["retrieval"][name][key]["origin_counts"]
            )


if __name__ == "__main__":
    main()
