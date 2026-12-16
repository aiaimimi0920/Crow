"""Require current market movement to exceed a city's historical tracking error."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_breakaway import tick
from .run_city_path_match import checks
from .run_city_pulse import OMIT
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_MARKET_FORCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b7e0c42a1136fd3d3f2658942b8bb187f2c6d15fef755df8e975663447078eac"
LEDGER = OUTPUT_ROOT / "city-tracking-error-20261213-v1.json"
LEDGER_SHA = "5267433d50eebd2cc7d150a87b6a00c50ba14319a8b4160042c359cfdea44d8e"


def median2(ref: Calendar, m: date, at: date) -> int:
    span = [add_months(m, i) for i in range(-5, 1)]
    if any(ref[i][0] > at or ref[i][1].keys() != set(BASKET) for i in span):
        raise ValueError("late or incomplete market input")
    values = sorted(
        prod(1000 + tick(ref[i][1][city]) for i in span) - 1000**6 for city in BASKET
    )
    return values[7] + values[8]


def decide(c: dict, r: int, z: int) -> dict:
    old = c["forecast_pct"]
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    delta = 6 * z * r
    h = c["tracking"]
    flags = dict.fromkeys("BTSMN", False)
    if r * direction(q) < 0 and h:
        strong = delta > h["distance2"]
        tight = h["distance2"] < h["market2"]
        flags = {
            "B": strong,
            "T": tight,
            "S": delta > 0,
            "M": delta > h["local2"],
            "N": strong and tight,
        }
    pct.update({k: -q / 2 if v else q for k, v in flags.items()})
    if pct["T"] != old["B"]:
        raise ValueError("changed tracking control")
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(ref: Calendar, w: dict) -> dict:
    r = w["R"]
    m = date.fromisoformat(w["reference_month"] + "-01")
    z = median2(ref, m, date.fromisoformat(w["issued_on"])) if r else None
    return {
        **{k: w[k] for k in DATES},
        "R": r,
        "median2": z,
        "cities": {k: decide(c, r, z or 0) for k, c in w["cities"].items()},
    }


def audit(rows: list[dict]) -> dict:
    diag = diagnostics(rows)
    diag["vs_tracking"] = diag.pop("protected")
    outside = []
    others = []
    removed = []
    for w in rows:
        for k, c in w["cities"].items():
            if k != "北京":
                others.append(c)
            if w["origin"][:4] not in OMIT:
                outside.append(c)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["S"]:
                removed.append(c)
    return {
        **diag,
        "outside_three": paired(outside, "B", "Q"),
        "without_beijing": paired(others, "B", "Q"),
        "vs_sign": paired(removed, "B", "S"),
    }


def evaluate(cal: Calendar, ref: Calendar, prior: dict) -> dict:
    windows = prior["windows"]
    calls = [project(ref, w) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "diagnostics": audit(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(
            stats["scores"][k] != prior[key]["scores"]["B" if k == "T" else k]
            for k in "UFAQT"
        ):
            raise ValueError("changed reference scores")
        out[key] = stats
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, ref, prices, _, _ = load_inputs()
    for path, digest in old["code_sha256"].items():
        _verified(ROOT / path, digest)
    for path, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    if meta["retrieval"] != old["retrieval"] or tuple(old["basket"]) != BASKET:
        raise ValueError("changed reference clock or basket")
    code = old["code_sha256"].copy()
    code["scripts/analysis/run_city_market_force.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {s: evaluate(prices[name], ref, p) for s, p in stages.items()}
        d = panel["initial"]["diagnostics"]
        gates[name] = {
            **checks(panel),
            **{
                k: d[k]["net"] > 0
                for k in ("outside_years", "outside_three", "without_beijing")
            },
            "turns": d["turn_up"]["net"] + d["turn_down"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
        }
        proxy[name] = panel
    return {
        **old,
        "kind": "resale_market_force_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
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
