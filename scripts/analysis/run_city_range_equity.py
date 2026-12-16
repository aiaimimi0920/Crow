"""Test absolute, not just relative, equity returns against frozen six-month amendments."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_equity_source import Quotes, load
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_pressure import quarter
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_equity import BUNDLE
from .run_city_path_match import checks
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RANGE_EQUITY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a33791fcddc5a708ff4a6db701d40dbb6e8b3d4084bb3976aa585d7982b56d91"
LEDGER = OUTPUT_ROOT / "city-range-20261213-v1.json"
LEDGER_SHA = "bd807eb293c46220bf18e8d46f8b6a8dc92f6fed533f7a74ef2d678a164c178f"


def absolute(quotes: Quotes, at: date) -> dict | None:
    relative = quarter(quotes, at)
    if relative is None:
        return None
    start, stop = (date.fromisoformat(relative[k]) for k in ("start", "stop"))
    sides = set()
    for x in (quotes.daily[start], quotes.monthly.get(start, quotes.daily[start])):
        for y in (quotes.daily[stop], quotes.monthly.get(stop, quotes.daily[stop])):
            sides.add(tuple((b > a) - (b < a) for a, b in zip(x, y, strict=True)))
    if len(sides) != 1:
        raise ValueError("ambiguous absolute equity direction")
    ((realty, broad),) = sides
    return {**relative, "realty": realty, "broad": broad}


def decide(old: dict, e: dict | None) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q, t = pct["Q"], old["N"]
    if t != q and (not direction(q) or t != -q / 2):
        raise ValueError("invalid six-month control")
    pct.update(dict.fromkeys("BTSMN", t))
    if e and t != q:
        side = direction(q)
        for k, key in (("S", "side"), ("M", "broad"), ("N", "realty")):
            if side == e[key]:
                pct[k] = q
        if e["realty"] == e["broad"] == side:
            pct["B"] = q
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
    }


def project(w: dict, e: dict | None) -> dict:
    if e and not e["start"] < e["stop"] < w["issued_on"]:
        raise ValueError("late or inverted equity evidence")
    return {
        **{k: w[k] for k in DATES},
        "equity": e,
        "cities": {k: decide(c["forecast_pct"], e) for k, c in w["cities"].items()},
    }


def audit(rows: list[dict]) -> dict:
    changed = {}
    episodes: list[list[str]] = []
    outside = []
    june = []
    active = False
    for w in rows:
        day = w["origin"]
        values = w["cities"].values()
        if day[:4] not in {"2015", "2021", "2023"}:
            outside.extend(values)
        if day[:7] == "2015-06":
            june.extend(values)
        veto = [c for c in values if c["forecast_sign"]["B"] != c["forecast_sign"]["T"]]
        if veto:
            changed[day] = paired(veto, "B", "T")
            if not active:
                episodes.append([])
            episodes[-1].append(day)
        active = bool(veto)
    return {
        **diagnostics(rows),
        "outside_three": {k: paired(outside, "B", k) for k in "QT"},
        "june_2015": {k: paired(june, "B", k) for k in "QT"},
        "veto_by_origin": changed,
        "runs": episodes,
    }


def evaluate(cal: Calendar, prior: dict, quotes: Quotes) -> dict:
    windows = prior["windows"]
    calls = [
        project(w, absolute(quotes, date.fromisoformat(w["issued_on"])))
        for w in windows
    ]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    result: dict = {"windows": rows, "diagnostics": audit(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(
            stats["scores"][k] != prior[key]["scores"]["N" if k == "T" else k]
            for k in "UFAQT"
        ):
            raise ValueError("changed reference scores")
        result[key] = stats
    return result


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _, _ = load_inputs()
    for name, digest in old["code_sha256"].items():
        _verified(ROOT / name, digest)
    if old["inputs"] != meta["inputs"] or old["retrieval"] != meta["retrieval"]:
        raise ValueError("different panel inputs or availability")
    quotes, _ = load(BUNDLE)
    if str(quotes.taken) != meta["first_retrieval"]["equity_bundle"]:
        raise ValueError("changed actual quote availability")
    code = old["code_sha256"].copy()
    code["scripts/analysis/run_city_range_equity.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {k: evaluate(prices[name], g, quotes) for k, g in stages.items()}
        proxy[name] = panel
        d = panel["initial"]["diagnostics"]
        gates[name] = {
            **checks(panel),
            "outside_years": d["outside_years"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
            "update_vs_T": panel["revision"]["all"]["pairs"]["B-T"]["net"] >= 0,
            "outside_three": all(s["net"] > 0 for s in d["outside_three"].values()),
        }
    return {
        **old,
        "kind": "resale_range_equity_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**meta["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    data = build()
    raw = (
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), data["passed"])


if __name__ == "__main__":
    main()
