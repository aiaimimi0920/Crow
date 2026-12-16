"""Replay the frozen age-dependent path comparison without network or live data."""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month import contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_candidates,
    city_decay,
    city_decay_history,
    city_decay_metrics,
    city_market,
    city_regime,
    city_rolling,
)
from .city_decay import expand, matched
from .city_decay_metrics import decision, period, summarize
from .city_legacy import BEIJING
from .city_market import Release
from .city_rolling import HORIZON, Bulletin, Clock, replay
from .run_city_regime import _verified

PREVIOUS = OUTPUT_ROOT / "city-regime-20261212-v1.json"
PREVIOUS_SHA = "cea2f47a02603e3893b185fab8b17fdebe7cd4a7321348185ac1f715ba85968f"
EARLY = OUTPUT_ROOT / "nbs-history-201301-201412-v1.json"
EARLY_SHA = "6b12260bc0fe241c01b876166aad36ccb6628aabd3d3b783acffffc8ea973a33"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_DECAY_PROTOCOL_20261212.md"
PROTOCOL_SHA = "eb34d7451ab0cc364544b2d744e2997492d40ca969df0bfc6ff909e58ede63af"
AS_OF = date(2026, 12, 12)


def _records(sources: list[dict]) -> list[Bulletin]:
    """The two exact input digests are verified before decoding the arrays."""
    records = []
    for i, source in enumerate(sources):
        month = date.fromisoformat(source["observation_month"] + "-01")
        stamp = datetime.fromisoformat(source["input_available_at"])
        if stamp.tzinfo is None or month != contracts.add_months(date(2013, 1, 1), i):
            raise ValueError("invalid or discontinuous observation series")
        retrieved = stamp.astimezone(BEIJING).date()
        if retrieved > AS_OF:
            raise ValueError("future input")
        if "public_by_day" in source:
            public = date.fromisoformat(source["public_by_day"])
        else:
            public = (
                datetime.fromisoformat(source["published_at"])
                .astimezone(BEIJING)
                .date()
            )
        records.append(
            Bulletin(Release(month, retrieved, source["city_indices"], False), public)
        )
    return records


def _panel(
    records: list[Bulletin], frozen: dict, clock: Clock, day: int | None
) -> dict:
    first = contracts.add_months(
        records[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    last = contracts.add_months(records[-1].release.month, -HORIZON)
    base = replay(records, first, last, AS_OF, clock=clock, day=day)
    old = city_regime.classify(records, base)
    if [w for w in old if period(w) == "reviewed"] != frozen["windows"]:
        raise ValueError("reviewed features, comparators or targets changed")
    windows = expand(records, old)
    return {
        "evidence": base["evidence"],
        "all": summarize(windows),
        "periods": {
            k: summarize([w for w in windows if period(w) == k])
            for k in ("earlier_only", "boundary", "reviewed")
        },
        "windows": windows,
    }


def _comparison(records: list[Bulletin], previous: dict, clock: Clock) -> dict:
    panels = {
        k: _panel(records, previous[clock][k], clock, day)
        for k, day in (("day_12", 12), ("month_end", None))
    }
    ends = panels["month_end"]["windows"]
    days = panels["day_12"]["windows"]
    panels["matched"] = {
        "all": matched(ends, days),
        "periods": {
            k: matched(
                [w for w in ends if period(w) == k], [w for w in days if period(w) == k]
            )
            for k in ("earlier_only", "boundary", "reviewed")
        },
    }
    return panels


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    previous = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    sources = [*json.loads(_verified(EARLY, EARLY_SHA)), *previous["sources"]]
    records = _records(sources)
    proxy = _comparison(records, previous, "publication_proxy")
    strict = _comparison(records, previous, "retrieval")
    now = AS_OF.replace(day=1)
    origin = city_regime.classify(
        records, replay(records, now, now, AS_OF, clock="retrieval", day=12)
    )[0]
    if (
        origin["status"] != "target_unavailable"
        or {"clock": "retrieval", "accuracy": None, **origin} != previous["forward"]
    ):
        raise ValueError("expected unchanged unscored forward scenario")
    programs = (
        __file__,
        city_decay.__file__,
        city_decay_history.__file__,
        city_decay_metrics.__file__,
        city_rolling.__file__,
        city_candidates.__file__,
        city_market.__file__,
        city_regime.__file__,
        contracts.__file__,
    )
    return {
        "kind": "city_signal_age_decay_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "previous_sha256": PREVIOUS_SHA,
        "protocol_sha256": PROTOCOL_SHA,
        "early_sha256": EARLY_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "sources": sources,
        "half_life_months_assumed": city_market.LOOKBACK,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "historical_vintage_verified": False,
        "limitations": [
            "Retrospective publication masks do not establish original vintages.",
            "Overlapping targets and city co-movement are not independent replications.",
            "Equal-total and decayed paths have the same terminal forecast.",
            "Swap attribution is arithmetic, not causal.",
        ],
        "retrieval": strict,
        "publication_proxy": proxy,
        "exploratory_decision": decision(proxy),
        "forward": {
            "clock": "retrieval",
            "accuracy": None,
            **expand(records, [origin])[0],
        },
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
    for k in ("day_12", "month_end"):
        print(
            k,
            result["publication_proxy"][k]["all"]["overall"],
            result["retrieval"][k]["all"]["origin_counts"],
        )


if __name__ == "__main__":
    main()
