"""Frozen, paired day-12 and in-month tests of seasonally adjusted momentum."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_direction import records
from .city_rolling import Bulletin, Clock
from .city_season import predict, reconcile
from .city_season_metrics import decision, evaluate
from .run_city_bridge import EXTRA, EXTRA_SHA, SEGMENTS
from .run_city_credit import FROZEN, FROZEN_SHA
from .run_city_pivot import FILES
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SEASON_PROTOCOL_20261212.md"
PROTOCOL_SHA = "872c921c1213a6d23ac5c7e352c994f3678ede5a9784d94d0c2fbb0681e8fce3"
BRIDGE = OUTPUT_ROOT / "city-bridge-20261212-v1.json"
BRIDGE_SHA = "869f3b84943df9f2a40e72389732a99d0a8113f27c92689104488b4c3e9c4db9"


def replay(
    parts: list[list[Bulletin]], prior: dict, clock: Clock, *, aggregate: bool
) -> dict:
    panels = {str(b.release.month)[:7]: part for part in parts for b in part}
    result = {}
    for stage in STAGES:
        original = prior[stage]
        forecasts = []
        for w in original["windows"]:
            at = date.fromisoformat(w["issued_on"])
            origin = date.fromisoformat(w["origin"])
            if (at == origin) != (stage == "initial"):
                raise ValueError("unexpected forecast date")
            pred = predict(panels[w["origin"][:7]], origin, at, clock)
            forecasts.append(reconcile(pred, w))
        report = evaluate(forecasts, aggregate)
        score = original["overall"] if aggregate else original["all"]["overall"]
        if (
            report["all"]["overall"]["initial"] != score["initial"]
            or report["all"]["pivot"] != score["candidate"]
        ):
            raise ValueError("changed historical controls")
        result[stage] = report
    return result


def current(rows: list[Bulletin], prior: dict) -> dict:
    if prior["clock"] != "retrieval" or prior["accuracy"] is not None:
        raise ValueError("forward call must be unscored and based on retrieval")
    pred = predict(rows, AS_OF, AS_OF, "retrieval")
    return {
        **reconcile(pred, prior, forward=True),
        "clock": "retrieval",
        "accuracy": None,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    inputs = {
        "pivot": (FROZEN, FROZEN_SHA),
        "bridge": (BRIDGE, BRIDGE_SHA),
        "extra": (EXTRA, EXTRA_SHA),
        **{k: FILES[k] for k in ("primary", "early", "recent", "confirm")},
    }
    data = {
        k: json.loads(_verified(path, digest)) for k, (path, digest) in inputs.items()
    }
    for key in ("bridge", "pivot"):
        _verified(
            ROOT / f"scripts/analysis/run_city_{key}.py", data[key]["script_sha256"]
        )
    for name, digest in data["confirm"]["code_sha256"].items():
        _verified(ROOT / name, digest)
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
        return {
            "aggregate": replay(
                [rows], data["pivot"][clock]["aggregate"], clock, aggregate=True
            ),
            "sizes": {
                band: replay(
                    parts[band],
                    data["bridge"][clock]["sizes"][band],
                    clock,
                    aggregate=False,
                )
                for band in BANDS
            },
        }

    proxy = study("publication_proxy")
    scripts = (
        "city_season",
        "city_season_metrics",
        "run_city_season",
        "city_credit_metrics",
    )
    return {
        "kind": "four_city_season_transfer_v1",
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
        "forward": current(rows, data["confirm"]["forward"]),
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
