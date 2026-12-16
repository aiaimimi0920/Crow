"""Replace only the money level vote; audit the best possible reach of one replacement."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_turn_gate import score
from .run_city_path_match import checks
from .run_city_pulse import LEDGER as RANGE
from .run_city_pulse import LEDGER_SHA as RANGE_SHA
from .run_city_pulse import OMIT, decide, inspect
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PULSE_CHANGE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ff099e72ea5b196a5a213fa2f15f95ea7d4f6aab74daad5ee8bfb18fb6121128"
LEDGER = OUTPUT_ROOT / "city-pulse-20261213-v1.json"
LEDGER_SHA = "d807b210454fadf50a077c0ca6828e1a7e9cbbf30c364f48348871f19a31030f"
PRESSURE = "city-pressure-gap-20261213-v1.json"


def project(w: dict, base: dict, info: dict) -> dict:
    if any(w[k] != base[k] or w[k] != info[k] for k in DATES):
        raise ValueError("changed issue or observation month")
    e = info["evidence"]
    money = e["money"]
    if (money["sign"] and money["public_or_taken_by"] >= w["issued_on"]) or e["sides"][
        "S"
    ] != base["votes"]["S"]:
        raise ValueError("late money or inconsistent sales")
    votes = {**base["votes"], "W": money["sign"]}
    cells = {}
    for city, c in w["cities"].items():
        out = decide(
            base["cities"][city],
            base["market"],
            c["speed"],
            list(w["reference_speed"].values()),
            votes,
        )
        if (
            out["eligible"] != c["eligible"]
            or out["forecast_pct"]["T"] != c["forecast_pct"]["T"]
        ):
            raise ValueError("changed price test")
        for key in ("forecast_sign", "forecast_pct"):
            out[key]["H"] = c[key]["B"]
        cells[city] = out
    return {**{k: w[k] for k in DATES}, "votes": votes, "money": money, "cities": cells}


def bound(rows: list[dict], side: int, start: str) -> dict:
    totals: Counter[str] = Counter(gained=0, lost=0)
    previous: dict[str, int] = {}
    full = outside = 0
    for w in rows:
        day = w["origin"]
        other = sum(w["votes"][k] == -side for k in "SC")
        net = 0
        for city, c in w["cities"].items():
            y = c["observed_sign"]
            turn = previous.get(city, 0) * y < 0
            previous[city] = y
            s = c["forecast_sign"]
            if day < start or s["Q"] != side:
                continue
            active = c["eligible"]
            price = s["T"] != side
            possible = price and other > 0
            if price:
                net += int(y == -side) - int(y == side)
            for label, flag in (("all", True), ("missed_turn", turn and y != side)):
                if not flag:
                    continue
                totals[label] += 1
                totals[label + "_eligible"] += active
                totals[label + "_price"] += price
                totals[label + "_possible"] += possible
                totals[label + "_forced"] += price and other == 2
                totals[label + "_old"] += s["H"] != side
                totals[label + "_new"] += s["B"] != side
            if s["B"] != side:
                totals["gained"] += y == -side
                totals["lost"] += y == side
        amount = net if other == 2 else max(net, 0) if other else 0
        full += amount
        if day[:4] not in OMIT:
            outside += amount
    return {**totals, "upper": full, "upper_outside_three": outside}


def limits(rows: list[dict], start: str) -> dict:
    return {str(s): bound(rows, s, start) for s in (-1, 1)}


def combine(proxy: dict, stage: str) -> dict:
    batches = [p[stage]["windows"][-156:] for p in proxy.values()]
    rows = []
    for group in zip(*batches, strict=True):
        w = group[0]
        if any(any(a[k] != w[k] for k in (*DATES, "votes")) for a in group):
            raise ValueError("inconsistent cross-city timeline")
        cells = {k: c for a in group for k, c in a["cities"].items()}
        if len(cells) != 52:
            raise ValueError("overlapping or incomplete panels")
        rows.append({**w, "cities": cells})
    return limits(rows, "2013-06")


def evaluate(cal: Calendar, prior: dict, base: dict, events: dict) -> dict:
    windows = prior["windows"]
    calls = [
        project(w, a, events[w["origin"]])
        for w, a in zip(windows, base["windows"], strict=True)
    ]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {
        "windows": rows,
        "diagnostics": diagnostics(rows),
        "limits": limits(rows, rows[0]["origin"]),
    }
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, (*PAIRS, "B-H", "H-Q"))
        if any(
            stats["scores"][k] != prior[key]["scores"]["B" if k == "H" else k]
            for k in "UFAQTH"
        ):
            raise ValueError("changed reference scores")
        out[key] = {**stats, "turns": inspect(rows, group[0]["origin"])}
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _, _ = load_inputs()
    for path, digest in old["code_sha256"].items():
        _verified(ROOT / path, digest)
    if (
        old["inputs"] != {**meta["inputs"], RANGE.name: RANGE_SHA}
        or old["retrieval"] != meta["retrieval"]
    ):
        raise ValueError("panel or availability drift")
    prior = json.loads(_verified(RANGE, old["inputs"][RANGE.name]))["publication_proxy"]
    gap = json.loads(_verified(OUTPUT_ROOT / PRESSURE, old["inputs"][PRESSURE]))[
        "market"
    ]
    events = {stage: {w["origin"]: w for w in g["windows"]} for stage, g in gap.items()}
    code = old["code_sha256"].copy()
    code["scripts/analysis/run_city_pulse_change.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {
            s: evaluate(prices[name], p, prior[name][s], events[s])
            for s, p in stages.items()
        }
        d = panel["initial"]["diagnostics"]
        groups = panel["initial"]["all"]["turns"]["groups"]
        gates[name] = {
            **checks(panel),
            "outside_years": d["outside_years"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
            "outside_three": groups["outside_three"]["net"] > 0,
            "turns": groups["up"]["net"] + groups["down"]["net"] > 0,
            "beat_old": panel["initial"]["all"]["pairs"]["B-H"]["net"] > 0,
            "update_old": panel["revision"]["all"]["pairs"]["B-H"]["net"] >= 0,
        }
        proxy[name] = panel
    return {
        **old,
        "code_sha256": code,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "kind": "resale_pulse_change_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
        "pooled_limits": {s: combine(proxy, s) for s in ("initial", "revision")},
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
