"""Test local confirmation before withdrawing an isolated reversal call."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified
from .run_city_repeat_warning import effect, path
from .run_city_warning_echo import clock

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_WARNING_BREAK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "5c2cc5335605980cd62119b487551fdcdf1572dfdda1469de46d1edfcec0150a"
PARENT = OUTPUT_ROOT / "city-warning-echo-20261213-v1.json"
PARENT_SHA = "09de910273be9127d5a8343f76292745cc9eb1bb3c8d100018da7508dd170f42"
MODES = ("parent", "local", "only_echo", "only_majority", "quarter", "two", "both")


def select(alert: dict, ticks: list[int]) -> dict:
    sign = -alert["side"]
    ready = len(ticks) == 3
    quarter = ready and sign * (prod(ticks) - 1000**3) > 0
    two = ready and all(sign * (v - 1000) > 0 for v in ticks[-2:])
    local = ready and not quarter and not two
    parent = alert["both"]
    return {
        "side": alert["side"],
        "ticks": ticks,
        "parent": parent,
        "local": local,
        "only_echo": local and alert["isolated"],
        "only_majority": local and alert["minority"],
        "quarter": ready and parent and not quarter,
        "two": ready and parent and not two,
        "both": parent and local,
    }


def decide(f: dict, old: dict, info: dict | None) -> dict:
    flags = info or {}
    prior = old["forecast_pct"]
    changed = prior["N"] != prior["X"]
    if prior["X"] != f["B"] or (info and changed):
        raise ValueError("changed base")
    out = forecast(
        f,
        (
            changed or flags.get("both", False),
            changed or flags.get("quarter", False),
            changed,
        ),
        warning=info,
    )
    if any(out["forecast_pct"][k] != prior[k] for k in "UQTDZXN"):
        raise ValueError("changed original forecast")
    return out


def compare(ws: list[dict]) -> dict:
    return {
        mode: effect([c for w in ws for c in w["cities"].values()], mode)
        for mode in MODES
    }


def focus(ws: list[dict]) -> dict:
    rows = [c for w in ws for c in w["cities"].values()]
    return {
        **overview(ws),
        "warnings": compare(ws),
        "weak_years": compare([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
        "by_side": {
            str(s): {
                m: effect([c for c in rows if c["observed_sign"] == s], m)
                for m in MODES
            }
            for s in (-1, 1)
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    prior = {
        (clock(w), k): c
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        key = clock(w)
        m = date.fromisoformat(key[2] + "-01")
        at = date.fromisoformat(key[1])
        result = {}
        for k, c in w["cities"].items():
            old = prior.pop((key, k))
            info = None
            if old["warning"]:
                info = select(old["warning"], path(cal, k, m, at, 3))
            result[k] = decide(c["forecast_pct"], old, info)
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_warning_break", rule, focus)
    if prior:
        raise ValueError("unmatched prior predictions")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        f = g["focus"]
        result["checks"][stage + "_outside_two"] = f["outside_two"]["net"] > 0
        result["checks"][stage + "_weak_years"] = f["weak_years"]["both"]["net"] >= 0
        gains = f["warnings"]

        checks = result["checks"]
        checks[stage + "_independent"] = gains["both"]["net"] > max(
            gains[k]["net"] for k in ("local", "only_echo", "only_majority")
        )
        checks[stage + "_magnitude"] = (
            gains["both"]["mae_delta_pp"] <= gains["parent"]["mae_delta_pp"]
        )
        for name in ("primary", "external"):
            panel = result["publication_proxy"][name][stage]
            x = panel["warnings"] = compare(panel["windows"])
            checks[name + "_" + stage + "_parent"] = (
                x["both"]["net"] >= x["parent"]["net"]
            )
    return gates(result)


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
