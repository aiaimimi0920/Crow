"""Check both timing contrasts on the old panels and two previously unused groups."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_decay_stability import DRAWS, SEED
from .city_direction_metrics import error, hit, scores
from .city_region_metrics import contrasts
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_timing import replay
from .city_timing_source import (
    NEW,
    PREVIOUS,
    PREVIOUS_SHA,
    PROTOCOL,
    PROTOCOL_SHA,
    SOURCE_SHA,
    panel,
)
from .city_turn_gate import checks
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

SOURCE = OUTPUT_ROOT / "city-timing-source-20261213-v2.json"
SOURCE_DIGEST = "432b07b455a364157831807f0c12c1cd74da4e7e73d7a06b2a06e62d2a26cb60"
KEYS = ("U", "F", "A", "S", "T")
PAIRS = ("A-U", "F-U", "S-U", "T-U", "A-F", "S-T", "S-A", "T-F")


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced timing panel")
    days = [w["origin"] for w in rows]
    cs = [c for w in rows for c in w["cities"].values()]
    if any(
        bool(c["forecast_sign"][k]) != bool(c["forecast_sign"]["U"])
        for c in cs
        for k in KEYS
    ):
        raise ValueError("coverage changed")

    def compare(cells: list[dict]) -> dict:
        return {p: paired(cells, p[0], p[2]) for p in PAIRS}

    monthly = {
        k: np.array([(hit(c, k), error(c, k)) for c in cs])
        .reshape(len(days), -1, 2)
        .sum(axis=1)
        for k in KEYS
    }
    delta = {p: monthly[p[0]] - monthly[p[2]] for p in PAIRS}
    return {
        "n": len(cs),
        "first": days[0],
        "last": days[-1],
        "scores": {k: scores(cs, k) for k in KEYS},
        "pairs": compare(cs),
        "by_city": {
            k: compare([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "by_truth": {
            str(s): compare([c for c in cs if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "omit_year": {
            y: {
                p: int(a[[d[:4] != y for d in days], 0].sum()) for p, a in delta.items()
            }
            for y in sorted({d[:4] for d in days})
        },
        "intervals": contrasts(delta, days, len(cs)),
    }


def evaluate(rows: list[dict], previous: dict | None, primary: bool) -> dict:
    if len(rows) != (175 if primary else 156) or rows[-70]["origin"] != "2020-07-12":
        raise ValueError("unexpected timing window")
    split = next(i for i, w in enumerate(rows) if w["warm"])
    if not all(w["warm"] for w in rows[split:]):
        raise ValueError("interrupted eligibility")
    out: dict = {"windows": rows}
    for key, part in (
        ("all", rows),
        ("matched", rows[-156:]),
        ("recent", rows[-70:]),
        ("before", rows[:split]),
        ("fitted", rows[split:]),
    ):
        if key == "matched" and not primary:
            continue
        stats = summary(part)
        if (
            previous
            and key != "before"
            and any(
                stats["scores"][k] != previous[key]["scores"][k]
                for k in ("U", "F", "S")
            )
        ):
            raise ValueError("changed U, F or S")
        out[key] = stats
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(PREVIOUS, PREVIOUS_SHA))
    source = json.loads(_verified(SOURCE, SOURCE_DIGEST))
    if (
        source["protocol_sha256"] != PROTOCOL_SHA
        or source["parent_sha256"] != SOURCE_SHA
    ):
        raise ValueError("changed source audit")
    code = base["code_sha256"].copy()
    code["scripts/analysis/city_timing_source.py"] = source["extractor_sha256"]
    for path, digest in code.items():
        _verified(ROOT / path, digest)
    for module in ("city_timing", "run_city_timing"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    sources = {}
    for name, digest in base["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in (DATA.name, REGIONAL.name):
            sources[name] = json.loads(raw)["sources"]
    ref, actual = calendars(sources[DATA.name], sources[REGIONAL.name])
    fresh, gaps, first = panel(source["sources"])
    if gaps != source["gaps"] or base["verified_forecast_accuracy"] is not None:
        raise ValueError("changed coverage or live evidence")
    earliest = min(first, min(day for day, _ in actual.values()))
    old = base["publication_proxy"]
    proxy: dict[str, dict] = {}
    for name in ("primary", "external", "replication", "fresh"):
        proxy[name] = {}
        for stage in GAP:
            prior = old["external" if name == "fresh" else name][stage]
            schedule = prior["windows"]
            if any(w["issued_on"] >= str(earliest) for w in schedule):
                raise ValueError("reassess actual availability")
            new = name == "fresh"
            rows = replay(ref, stage, schedule, fresh if new else None)
            if new and any(w["cities"].keys() != set(NEW) for w in rows):
                raise ValueError("unexpected new panel")
            proxy[name][stage] = evaluate(
                rows, None if new else prior, name == "primary"
            )
    gates = {k: checks(p, "A") for k, p in proxy.items()}
    return {
        "kind": "resale_breadth_timing_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **base["inputs"],
            PREVIOUS.name: PREVIOUS_SHA,
            SOURCE.name: SOURCE_DIGEST,
        },
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {
            **base["retrieval"],
            "fresh": {stage: {"windows": [], "accuracy": None} for stage in GAP},
        },
        "first_fresh_retrieval": str(first),
        "publication_proxy": proxy,
        "fresh_gaps": gaps,
        "sensitivity_only": [*base["sensitivity_only"], *(["fresh"] if gaps else [])],
        "checks": gates,
        "passed": not gaps
        and all(all(gates[k].values()) for k in ("primary", "external", "fresh")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"], result["checks"])


if __name__ == "__main__":
    main()
