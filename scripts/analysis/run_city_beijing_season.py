"""Replay a local turnover signal versus four-city Q without backdating evidence."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_beijing_season import VARIANTS, citations, project
from .city_beijing_volume import CHECKED, CITY, START, Calendar
from .city_calibration_panel import Calendar as Prices
from .city_five_panels import load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .run_city_beijing_volume import DOCS, SOURCES, SOURCES_SHA
from .run_city_regime import _verified

PROTOCOL = DOCS / "CITY_BEIJING_SEASON_PROTOCOL_20261213.md"
PROTOCOL_SHA = "fa8a1a84ac2e3db8e12abfc89ea6d2c889a76973eddca2d342f30800819818c5"
EXTRA = DOCS / "CITY_BEIJING_SEASON_SOURCES_20261213.csv"
EXTRA_SHA = "5efdd46b4239bd94d49b2acba7555aee85d25e4ee3b18ac05bc3c0afa1c43954"
PARENT = OUTPUT_ROOT / "city-pulse-20261213-v1.json"
PARENT_SHA = "d807b210454fadf50a077c0ca6828e1a7e9cbbf30c364f48348871f19a31030f"


def audit(ws: list[dict]) -> dict:
    first = []
    changed = []
    due = START
    counts: Counter[str] = Counter()
    for w in ws:
        t = date.fromisoformat(w["origin"])
        c = w["cities"][CITY]
        s = c["forecast_sign"]
        v = w["volume"]
        counts[v["status"]] += 1
        counts["different"] += any(a != b for a, b in v["ranges"].values())
        counts["opposite"] += s["T"] != s["Q"]
        counts["opposite_misses"] += s["T"] != s["Q"] and s["Q"] != c["observed_sign"]
        if s["Q"] < 0 < c["observed_sign"]:
            counts["missed_up"] += 1
            counts["volume_up"] += v["vote"] > 0
            counts["corrected_up"] += s["B"] > 0
        if s["B"] != s["Q"]:
            changed.append(w["origin"])
            if t >= due:
                first.append(c)
                due = add_months(t, 6)
    return {
        "counts": dict(counts),
        "changed": changed,
        "separated": paired(first, "B", "Q"),
    }


def evaluate(prices: Prices, cal: Calendar, old: dict, stage: str) -> dict:
    windows = old["windows"]
    calls = [project(cal, w, stage) for w in windows]
    rows = [score(prices, c, w) for c, w in zip(calls, windows, strict=True)]
    local = [
        {**w, "cities": {CITY: w["cities"][CITY]}}
        for w in rows
        if w["origin"] >= str(START)
    ]
    if len(local) != 66 or local[-52]["origin"] != "2022-01-12":
        raise ValueError("different Beijing study period")
    out: dict = {"windows": rows, "audit": audit(local)}
    for key, group in (
        ("all", rows),
        ("recent", rows[-70:]),
        ("beijing", local),
        ("paired_history", local[-52:]),
    ):
        data = summarize(group, PAIRS)
        if key in old and any(
            data["scores"][k] != old[key]["scores"][k] for k in "UFAQ"
        ):
            raise ValueError("changed reference scores")
        out[key] = data
    return out


def checks(stages: dict) -> dict:
    result = {}
    for stage, p in stages.items():
        for period in ("all", "recent", "beijing"):
            g = p[period]
            b, q = (g["scores"][k] for k in "BQ")
            key = stage + "_" + period
            result[key] = (
                b["hits"] >= q["hits"] + int(stage == "initial")
                and b["directional_n"] == q["directional_n"]
                and b["balanced"] >= q["balanced"]
                and b["mae_pp"] <= q["mae_pp"] + EPSILON_PP
            )
            if stage == "initial":
                result[key + "_truth"] = all(
                    g["by_truth"][s]["B-Q"]["net"] >= 0 for s in ("-1", "1")
                )
                result[key + "_years"] = all(
                    v["B-Q"] > 0 for v in g["omit_year"].values()
                )
                result[key + "_blocks"] = all(
                    v["B-Q"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
                )
    pairs = stages["initial"]["beijing"]["pairs"]
    for k in "TSMN":
        result["control_" + k] = pairs["B-" + k]["net"] >= int(k in "TS")
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    original = _verified(SOURCES, SOURCES_SHA)
    extra = _verified(EXTRA, EXTRA_SHA)
    old = json.loads(_verified(PARENT, PARENT_SHA))
    code = old["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for name, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    for module in (
        "city_beijing_volume",
        "run_city_beijing_volume",
        "city_beijing_season",
        "run_city_beijing_season",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    meta, _, prices, _, _ = load_inputs()
    if meta["retrieval"] != old["retrieval"]:
        raise ValueError("review actual clock")
    stages = old["publication_proxy"]["primary"]
    variants = {}
    for version in VARIANTS:
        cal = citations(original, extra, version, "publication_proxy")
        variants[version] = {
            s: evaluate(prices["primary"], cal, g, s) for s, g in stages.items()
        }
    actual = citations(original, extra, "stress", "retrieval")
    if any(
        project(actual, w, s)["volume"].get("ranges")
        for s, g in stages.items()
        for w in g["windows"]
    ):
        raise ValueError("review retrieval clock")
    gates = checks(variants["signed"])
    return {
        "kind": "beijing_resale_season_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": code,
        "citations": {SOURCES.name: SOURCES_SHA, EXTRA.name: EXTRA_SHA},
        "seed": old["seed"],
        "draws": old["draws"],
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "retrieval": old["retrieval"]["primary"],
        "first_retrieval": {**old["first_retrieval"], "beijing_volume": str(CHECKED)},
        "publication_proxy": variants,
        "checks": gates,
        "passed": all(gates.values()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    raw = (
        json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
