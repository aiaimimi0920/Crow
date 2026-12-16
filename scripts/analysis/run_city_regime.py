"""Replay the pre-specified dual-signal rule on frozen Chinese resale indices."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month import city_reference, contracts
from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from . import (
    city_candidates,
    city_legacy,
    city_market,
    city_regime,
    city_regime_history,
    city_rolling,
)
from .city_regime import classify, period, summarize
from .city_rolling import EPSILON_PP, HORIZON, Bulletin, Clock, replay

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REGIME_PROTOCOL_20261212.md"
PROTOCOL_SHA = "4d9d17696c901172c0f5bd338b6b76fe24fac8fcf5aa5a6ed61a5ba69d90fc37"
HISTORY = OUTPUT_ROOT / "nbs-history-201501-201707-v1.json"
HISTORY_SHA = "00e01d844298a42668dd963723ae0b91409d3e5432a234606369359631c1bf00"
V1 = OUTPUT_ROOT / "city-realization-20261212-v1.json"
V1_SHA = "7aa34e47b9409fec4b06d3afc9b4abd06506027aa557ab02b88ec33cf650072b"
AS_OF = date(2026, 12, 12)


def _verified(path: Path, expected: str) -> bytes:
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"frozen input changed: {path.name}")
    return raw


def _check(windows: list[dict], frozen: list[dict]) -> None:
    if len(windows) != len(frozen):
        raise ValueError("reviewed origin count changed")
    for w, old in zip(windows, frozen, strict=True):
        if any(
            w.get(k) != old.get(k)
            for k in ("origin", "last_observation", "target_month", "status")
        ):
            raise ValueError("reviewed timeline changed")
        if w["status"] not in ("paired", "target_unavailable"):
            continue
        for city in contracts.TRAIN_CITIES:
            current = w["cities"][city]
            previous = old["cities"][city]
            if (
                current["observed_pct"] != previous["observed_pct"]
                or current["scenario_pct"]["half_guard"]
                != previous["scenario_pct"]["half_guard"]
            ):
                raise ValueError("reviewed comparator or target changed")


def _panel(
    records: list[Bulletin], frozen: dict, clock: Clock, day: int | None
) -> dict:
    first = contracts.add_months(
        records[0].release.month, city_market.LOOKBACK - 1 + city_market.MAX_RELEASE_LAG
    )
    last = contracts.add_months(records[-1].release.month, -HORIZON)
    base = replay(records, first, last, AS_OF, clock=clock, day=day)
    windows = classify(records, base)
    parts = {
        name: [w for w in windows if period(w) == name]
        for name in ("earlier_only", "boundary", "reviewed")
    }
    _check(parts["reviewed"], frozen["windows"])
    return {
        "evidence": base["evidence"],
        "all": summarize(windows),
        "periods": {name: summarize(group) for name, group in parts.items()},
        "earlier_before_first_reprint": summarize(
            [w for w in parts["earlier_only"] if w["target_month"] < "2017-02"]
        ),
        "windows": windows,
    }


def decision(proxy: dict) -> dict:
    primary = proxy["day_12"]["periods"]
    reviewed = primary["reviewed"]

    def improves(row: dict) -> bool:
        return bool(row["n"] and row["delta_pp"] < -EPSILON_PP)

    checks = {
        "reviewed_day_12": improves(reviewed["overall"]),
        "reviewed_month_end": improves(
            proxy["month_end"]["periods"]["reviewed"]["overall"]
        ),
        "reviewed_at_least_three_cities": sum(
            improves(o) for o in reviewed["by_city"].values()
        )
        >= 3,
        "earlier_day_12": improves(primary["earlier_only"]["overall"]),
    }
    return {"checks": checks, "candidate_for_further_validation": all(checks.values())}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(V1, V1_SHA))
    sources = json.loads(_verified(HISTORY, HISTORY_SHA))
    records = city_regime_history.bulletins(sources)
    older = [s for s in old["sources"] if s["observation_month"] < "2019-12"]
    records.extend(city_legacy.bulletin(s) for s in older)
    records.extend(city_rolling.bulletins(old["sources"][len(older) :]))
    for i, b in enumerate(records):
        if (
            b.release.month != contracts.add_months(date(2015, 1, 1), i)
            or b.release.available > AS_OF
        ):
            raise ValueError("unexpected time series gap or future retrieval")
    schedules = (("day_12", 12), ("month_end", None))
    proxy = {
        k: _panel(records, old["publication_proxy"][k], "publication_proxy", day)
        for k, day in schedules
    }
    strict = {
        k: _panel(records, old["retrieval"][k], "retrieval", day)
        for k, day in schedules
    }
    now = AS_OF.replace(day=1)
    forward = classify(
        records, replay(records, now, now, AS_OF, clock="retrieval", day=12)
    )[0]
    _check([forward], [old["forward"]])
    programs = (
        __file__,
        city_regime.__file__,
        city_regime_history.__file__,
        city_legacy.__file__,
        city_rolling.__file__,
        city_candidates.__file__,
        city_market.__file__,
        contracts.__file__,
        city_reference.__file__,
    )
    return {
        "kind": "city_regime_joint_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "previous_sha256": V1_SHA,
        "history_sha256": HISTORY_SHA,
        "code_sha256": {
            Path(p).resolve().relative_to(ROOT).as_posix(): sha256(
                Path(p).read_bytes()
            ).hexdigest()
            for p in programs
        },
        "sources": [*sources, *old["sources"]],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "community_valuation_accuracy": None,
        "limitations": [
            "Publication proxy uses today's versions. Retroactive diagnostics only.",
            "Four early observation months use cross-checked reprints, not original releases.",
            "Overlapping targets and city co-movement preclude treating rows as independent.",
        ],
        "retrieval": strict,
        "publication_proxy": proxy,
        "exploratory_decision": decision(proxy),
        "forward": {"clock": "retrieval", "accuracy": None, **forward},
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
    for k, panel in result["publication_proxy"].items():
        print(
            k,
            "proxy",
            panel["all"]["overall"],
            "strict",
            result["retrieval"][k]["all"]["origin_counts"],
        )


if __name__ == "__main__":
    main()
