"""Compare update protection with actual updated controls, never with the day-12 information set."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_direction import records
from .city_review import decision, evaluate, join, signals
from .city_rolling import Bulletin, Clock
from .run_city_bridge import EXTRA, EXTRA_SHA, SEGMENTS
from .run_city_pivot import FILES
from .run_city_precision import AS_OF
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REVIEW_PROTOCOL_20261212.md"
PROTOCOL_SHA = "5fc33ac38e2a03b4ca0b9c8508eed7fd3707cf698f5be0dbd7d0d162d1a79742"
SEASON = OUTPUT_ROOT / "city-season-20261212-v1.json"
SEASON_SHA = "e580b3e47cd52893fabdec58019087a1b57c5b3a43bc8de210813a43198c4898"


def replay(
    parts: list[list[Bulletin]], prior: dict, clock: Clock, *, aggregate: bool
) -> dict:
    panels = {str(b.release.month)[:7]: part for part in parts for b in part}
    day, new = prior["initial"], prior["revision"]
    matched = [
        join(panels[a["origin"][:7]], a, b, clock)
        for a, b in zip(day["windows"], new["windows"], strict=True)
    ]
    report = evaluate(matched, aggregate)
    for k in ("all", "recent"):
        if (
            report[k]["day"] != day[k]["overall"]["initial"]
            or report[k]["overall"]["initial"] != new[k]["overall"]["initial"]
            or report[k]["pivot"] != new[k]["pivot"]
        ):
            raise ValueError("reference forecasts changed")
    return report


def preview(rows: list[Bulletin], w: dict, prior: dict) -> dict:
    if (
        w["issued_on"] != str(AS_OF)
        or w["origin"] != w["issued_on"]
        or w["clock"] != "retrieval"
        or w["accuracy"] is not None
        or any(
            c["observed_pct"] is not None or c["observed_sign"] is not None
            for c in w["cities"].values()
        )
    ):
        raise ValueError("expected an unscored initial forecast")
    flags = signals(rows, w, "retrieval")
    if (
        prior["origin"] != w["origin"]
        or prior["last_observation"] != w["last_observation"]
        or prior["target_month"] != w["target_month"]
        or any(
            c["warning"] != prior["cities"][city]["warning"]
            for city, c in flags.items()
        )
    ):
        raise ValueError("different prior warnings")
    return {
        "origin": w["origin"],
        "last_observation": w["last_observation"],
        "clock": "retrieval",
        "target_month": w["target_month"],
        "cities": flags,
        "revision": None,
        "accuracy": None,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    inputs = {
        "season": (SEASON, SEASON_SHA),
        "extra": (EXTRA, EXTRA_SHA),
        **{k: FILES[k] for k in ("primary", "early", "recent", "precision")},
    }
    data = {
        k: json.loads(_verified(path, digest)) for k, (path, digest) in inputs.items()
    }
    for key in ("season", "precision"):
        for name, digest in data[key]["code_sha256"].items():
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
        ref = data["season"][clock]
        main = replay([rows], ref["aggregate"], clock, aggregate=True)
        for stage, k in (("initial", "day_signals"), ("revision", "updated_signals")):
            known = data["precision"][clock]["aggregate"]["windows"][stage]
            for w, old in zip(main["windows"], known, strict=True):
                if old["origin"] != w[
                    "origin" if stage == "initial" else "issued_on"
                ] or any(
                    c[k]["warning"] != old["cities"][city]["warning"]
                    for city, c in w["cities"].items()
                ):
                    raise ValueError("legacy warning drift")
        return {
            "aggregate": main,
            "sizes": {
                band: replay(parts[band], ref["sizes"][band], clock, aggregate=False)
                for band in BANDS
            },
        }

    proxy = study("publication_proxy")
    return {
        "kind": "four_city_season_review_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "as_of_beijing_day_end": str(AS_OF),
        "inputs": {p.name: h for p, h in inputs.values()},
        "code_sha256": {
            name: sha256((ROOT / name).read_bytes()).hexdigest()
            for name in (
                "scripts/analysis/city_review.py",
                "scripts/analysis/run_city_review.py",
            )
        },
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": study("retrieval"),
        "publication_proxy": proxy,
        "decision": decision(proxy),
        "forward": preview(
            rows, data["season"]["forward"], data["precision"]["forward"]
        ),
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
