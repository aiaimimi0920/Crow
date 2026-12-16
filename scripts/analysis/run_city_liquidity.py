"""Frozen replay of local price slowdowns and nationwide money growth."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_direction import records
from .city_liquidity import Calendar, attach, calendar, predict
from .city_liquidity_metrics import decision, evaluate
from .city_liquidity_source import PERIOD, PROTOCOL, PROTOCOL_SHA
from .city_rolling import Bulletin, Clock
from .run_city_bridge import EXTRA, EXTRA_SHA, SEGMENTS
from .run_city_credit import CREDIT_SHA
from .run_city_pivot import FILES
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_review import SEASON, SEASON_SHA

MONEY = OUTPUT_ROOT / "pbc-money-20261212-v1.json"
MONEY_SHA = "893725b1d430abfe0a0f25ada3cb3b5cffef7d5af3869c678e92a1404658c99d"


def replay(
    parts: list[list[Bulletin]],
    cal: Calendar,
    prior: dict,
    clock: Clock,
    *,
    aggregate: bool,
) -> dict:
    panels = {str(b.release.month)[:7]: part for part in parts for b in part}
    result = {}
    for stage in STAGES:
        original = prior[stage]
        matched = []
        for w in original["windows"]:
            at = date.fromisoformat(w["issued_on"])
            pred = predict(panels[w["origin"][:7]], cal, at, clock)
            matched.append(attach(pred, w))
        report = evaluate(matched, aggregate)
        for k in ("all", "recent"):
            if (
                report[k]["overall"]["initial"] != original[k]["overall"]["initial"]
                or report[k]["pivot"] != original[k]["pivot"]
            ):
                raise ValueError("changed reference scores")
        result[stage] = report
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    inputs = {
        "season": (SEASON, SEASON_SHA),
        "money": (MONEY, MONEY_SHA),
        "extra": (EXTRA, EXTRA_SHA),
        **{k: FILES[k] for k in ("primary", "early", "recent", "precision")},
    }
    data = {
        k: json.loads(_verified(path, digest)) for k, (path, digest) in inputs.items()
    }
    for key in ("season", "precision"):
        for name, digest in data[key]["code_sha256"].items():
            _verified(ROOT / name, digest)
    money = data["money"]
    _verified(
        ROOT / "scripts/analysis/city_liquidity_source.py", money["extractor_sha256"]
    )
    if (
        money["protocol_sha256"] != PROTOCOL_SHA
        or money["prior_sha256"] != CREDIT_SHA
        or tuple(x["observation_month"] for x in money["sources"]) != PERIOD
    ):
        raise ValueError("unexpected money supply lineage")
    rows = records(data["primary"]["sources"], AS_OF)
    sources = (
        data["extra"]["sources"] + data["early"]["sources"] + data["recent"]["sources"]
    )
    parts = {
        band: [
            records(
                [
                    {**s, "city_indices": s["bands"][band]}
                    for s in sources
                    if lo <= s["observation_month"] <= hi
                ],
                AS_OF,
            )
            for lo, hi in SEGMENTS
        ]
        for band in BANDS
    }

    def study(clock: Clock) -> dict:
        cal = calendar(money["sources"], AS_OF, clock)
        ref = data["season"][clock]
        return {
            "aggregate": replay([rows], cal, ref["aggregate"], clock, aggregate=True),
            "sizes": {
                band: replay(
                    parts[band], cal, ref["sizes"][band], clock, aggregate=False
                )
                for band in BANDS
            },
        }

    proxy = study("publication_proxy")
    current = predict(
        rows, calendar(money["sources"], AS_OF, "retrieval"), AS_OF, "retrieval"
    )
    now = attach(current, data["season"]["forward"], forward=True)
    scripts = (
        "run_city_liquidity",
        "city_liquidity",
        "city_liquidity_metrics",
        "run_city_pivot",
    )
    return {
        "kind": "four_city_money_growth_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "as_of_beijing_day_end": str(AS_OF),
        "inputs": {p.name: h for p, h in inputs.values()},
        "code_sha256": {
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (f"scripts/analysis/{s}.py" for s in scripts)
        },
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": study("retrieval"),
        "publication_proxy": proxy,
        "decision": decision(proxy),
        "forward": {**now, "clock": "retrieval", "accuracy": None},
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
