"""Recheck the pre-existing pivot at previously unscored floor-area origins."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth import update_panel
from .city_breadth_metrics import summarize
from .city_breadth_source import BANDS
from .city_bridge_source import PROTOCOL, PROTOCOL_SHA
from .city_direction import records
from .city_rolling import Clock
from .run_city_credit import FROZEN, FROZEN_SHA
from .run_city_pivot import FILES, compare, improves
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified

EXTRA = OUTPUT_ROOT / "nbs-size-201301-201306-v1.json"
EXTRA_SHA = "74007d583c7b3c0d94172c7000d100ac10f8fde3732d8554ab8f2ff6178c5e43"
SEGMENTS = (("2013-01", "2017-01"), ("2017-08", "2026-10"))


def months(start: str, count: int) -> tuple[str, ...]:
    first = date.fromisoformat(start + "-01")
    return tuple(str(add_months(first, i))[:7] + "-12" for i in range(count))


EXTENSION = months("2013-08", 6)
SEAM = months("2019-06", 13)
OLD = months("2014-02", 30) + months("2018-03", 15) + months("2020-07", 70)
ALL = tuple(sorted(EXTENSION + SEAM + OLD))


def rebuild(sources: list[dict], band: str, clock: Clock) -> dict[str, list[dict]]:
    merged: dict[str, list[dict]] = {stage: [] for stage in STAGES}
    accepted = 0
    for start, end in SEGMENTS:
        part = [
            {**s, "city_indices": s["bands"][band]}
            for s in sources
            if start <= s["observation_month"] <= end
        ]
        if (
            not part
            or part[0]["observation_month"] != start
            or part[-1]["observation_month"] != end
        ):
            raise ValueError("missing size segment boundary")
        accepted += len(part)
        rows = records(part, AS_OF)
        days = [r.release.month.replace(day=12) for r in rows[7:-6]]
        timing = update_panel(rows, days, AS_OF, clock)
        for stage in STAGES:
            merged[stage].extend(compare(rows, timing, stage, clock))
    if accepted != len(sources):
        raise ValueError("unexpected source outside segments")
    return merged


def check(rows: list[dict], old: list[dict], control: list[dict], clock: Clock) -> None:
    if clock == "retrieval":
        if rows or old or control:
            raise ValueError("unexpected historical retrieval")
        return
    if tuple(w["origin"] for w in rows) != ALL:
        raise ValueError("changed expanded calendar")
    replay = [w for w in rows if w["origin"] in OLD]
    if len(replay) != len(OLD) or replay != old:
        raise ValueError("changed previously scored windows")
    if len(control) != len(rows) or any(
        w[k] != v[k]
        for w, v in zip(rows, control, strict=True)
        for k in ("origin", "last_observation", "target_month", "issued_on")
    ):
        raise ValueError("aggregate and size clocks differ")


def partition(ws: list[dict]) -> dict:
    return {
        "windows": ws,
        "all": summarize(ws, intervals=False),
        **{
            key: summarize([w for w in ws if w["origin"] in dates], intervals=False)
            for key, dates in (
                ("earlier", EXTENSION),
                ("seam", SEAM),
                ("additional", EXTENSION + SEAM),
                ("old", OLD),
            )
        },
    }


def replay(sources: list[dict], prior: dict, clock: Clock) -> dict:
    control = {
        stage: [w for w in prior["aggregate"][stage]["windows"] if w["origin"] in ALL]
        for stage in STAGES
    }
    sizes = {}
    for band in BANDS:
        windows = rebuild(sources, band, clock)
        groups = {}
        for stage, rows in windows.items():
            frozen = prior["sizes"][band][stage]
            check(rows, frozen["windows"], control[stage], clock)
            groups[stage] = partition(rows)
            if groups[stage]["old"]["overall"] != frozen["overall"]:
                raise ValueError("old score changed")
        sizes[band] = groups
    return {"sizes": sizes, "aggregate": {k: partition(v) for k, v in control.items()}}


def decision(sizes: dict) -> dict:
    checks = {
        stage: [
            band
            for band in BANDS
            if improves(sizes[band][stage]["additional"], balanced=False)
        ]
        for stage in STAGES
    }
    return {
        "qualifying_bands": checks,
        "replicated": all(len(v) >= 2 for v in checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    prior = json.loads(_verified(FROZEN, FROZEN_SHA))
    _verified(ROOT / "scripts/analysis/run_city_pivot.py", prior["script_sha256"])
    data = {}
    for key in ("precision", "early", "recent"):
        path, digest = FILES[key]
        if prior["inputs"][path.name] != digest:
            raise ValueError("different source from pivot study")
        data[key] = json.loads(_verified(path, digest))
    for name, digest in data["precision"]["code_sha256"].items():
        _verified(ROOT / name, digest)
    extra = json.loads(_verified(EXTRA, EXTRA_SHA))
    _verified(
        ROOT / "scripts/analysis/city_bridge_source.py", extra["extractor_sha256"]
    )
    if extra["protocol_sha256"] != PROTOCOL_SHA:
        raise ValueError("unexpected protocol")
    sources = extra["sources"] + data["early"]["sources"] + data["recent"]["sources"]
    strict = replay(sources, prior["retrieval"], "retrieval")
    proxy = replay(sources, prior["publication_proxy"], "publication_proxy")
    return {
        "kind": "four_city_resale_size_seam_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "as_of_beijing_day_end": str(AS_OF),
        "inputs": {
            FROZEN.name: FROZEN_SHA,
            EXTRA.name: EXTRA_SHA,
            **{FILES[key][0].name: FILES[key][1] for key in data},
        },
        "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "retrieval": strict,
        "publication_proxy": proxy,
        "decision": decision(proxy["sizes"]),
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
