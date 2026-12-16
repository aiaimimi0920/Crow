"""Respect a local call on a new one-year record deviation from the market median."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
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
from .city_relative import GAP
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_path_match import checks
from .run_city_pulse import OMIT
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_BREAKAWAY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "0e10cb32b2f03f3bc14cbc012945b344d7a0460e8a6619107dd2bfb1dd337d4c"
LEDGER = OUTPUT_ROOT / "city-pulse-20261213-v1.json"
LEDGER_SHA = "d807b210454fadf50a077c0ca6828e1a7e9cbbf30c364f48348871f19a31030f"


def tick(index: float) -> int:
    value = round(index * 10)
    if value <= 0 or value != index * 10:
        raise ValueError("invalid monthly precision")
    return value - 1000


def record(x: list[int], market_twice: list[int]) -> dict:
    if len(x) != 13 or len(market_twice) != 13:
        raise ValueError("thirteen consecutive months required")
    gap = [2 * v - m for v, m in zip(x, market_twice, strict=True)]
    history = sorted(map(abs, gap[:-1]))
    return {
        "x": x[-1],
        "gap2": gap[-1],
        "peak_x": max(map(abs, x[:-1])),
        "peak2": history[-1],
        "middle4": history[5] + history[6],
        "short_peak2": max(map(abs, gap[-7:-1])),
    }


def features(
    cal: Calendar, ref: Calendar, month: date, at: date, cities: tuple[str, ...]
) -> dict:
    months = [add_months(month, i) for i in range(-12, 1)]
    if months[0] < max(min(cal), min(ref)):
        return {}
    market = []
    for m in months:
        if (
            max(cal[m][0], ref[m][0]) > at
            or cal[m][1].keys() != set(cities)
            or ref[m][1].keys() != set(BASKET)
        ):
            raise ValueError("unavailable or incomplete comparison")
        levels = sorted(tick(v) for v in ref[m][1].values())
        market.append(levels[7] + levels[8])
    return {k: record([tick(cal[m][1][k]) for m in months], market) for k in cities}


def decide(old: dict, signal: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    u, a, q = pct["U"], pct["A"], pct["Q"]
    eligible = direction(u) * direction(a) < 0 and a == q
    flags = dict.fromkeys("BTSMN", False)
    if eligible and signal:
        own = signal["x"] * u > 0
        both = own and signal["gap2"] * u > 0
        size = abs(signal["gap2"])
        flags = {
            "B": both and size > signal["peak2"],
            "T": both,
            "S": own and abs(signal["x"]) > signal["peak_x"],
            "M": both and size * 2 > signal["middle4"],
            "N": both and size > signal["short_peak2"],
        }
    pct.update({k: u if use else q for k, use in flags.items()})
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "eligible": eligible,
        "record": signal,
    }


def project(cal: Calendar, ref: Calendar, w: dict, stage: str) -> dict:
    at = date.fromisoformat(w["issued_on"])
    t = date.fromisoformat(w["origin"])
    m = add_months(t.replace(day=1), -GAP[stage])
    if str(m)[:7] != w["reference_month"] or at != (
        t if stage == "initial" else cal[m][0]
    ):
        raise ValueError("misaligned deviation clock")
    data = features(cal, ref, m, at, tuple(w["cities"]))
    return {
        **{k: w[k] for k in DATES},
        "cities": {
            k: decide(c["forecast_pct"], data.get(k, {}))
            for k, c in w["cities"].items()
        },
    }


def audit(rows: list[dict]) -> dict:
    events = diagnostics(rows)
    events["below_peak"] = events.pop("protected")
    for group in ("eligible", "outside_three", "without_beijing", "beijing_recovery"):
        items = []
        for w in rows:
            for k, c in w["cities"].items():
                if {
                    "eligible": c["eligible"] and bool(c["record"]),
                    "outside_three": w["origin"][:4] not in OMIT,
                    "without_beijing": k != "北京",
                    "beijing_recovery": k == "北京"
                    and "2014-12" <= w["origin"][:7] <= "2015-05",
                }[group]:
                    items.append(c)
        events[group] = paired(items, "B", "Q")
    return events


def evaluate(cal: Calendar, ref: Calendar, prior: dict, stage: str) -> dict:
    windows = prior["windows"]
    calls = [project(cal, ref, w, stage) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "diagnostics": audit(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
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
    if old["retrieval"] != meta["retrieval"] or tuple(old["basket"]) != BASKET:
        raise ValueError("review basket or actual availability")
    code = old["code_sha256"].copy()
    code["scripts/analysis/run_city_breakaway.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {s: evaluate(prices[name], ref, p, s) for s, p in stages.items()}
        d = panel["initial"]["diagnostics"]
        gates[name] = {
            **checks(panel),
            "outside_years": d["outside_years"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
            "outside_three": d["outside_three"]["net"] > 0,
            "turns": d["turn_up"]["net"] + d["turn_down"]["net"] > 0,
            "without_beijing": d["without_beijing"]["net"] > 0,
        }
        proxy[name] = panel
    return {
        **old,
        "code_sha256": code,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "kind": "resale_breakaway_v1",
        "protocol_sha256": PROTOCOL_SHA,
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
