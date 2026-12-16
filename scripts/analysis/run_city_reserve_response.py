"""Filter shared easing alerts with local relative strength at the issue date."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
from math import fsum, prod
from statistics import median

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import scores
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_early_cross_source import CSV as EARLY
from .city_early_cross_source import PEERS, decode
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_early_cross import extend
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified
from .run_city_repeat_warning import effect, path
from .run_city_reserve_pulse import CSV, better

PARENT = OUTPUT_ROOT / "city-reserve-pulse-20261213-v1.json"
PARENT_SHA = "c8aee2a11be82a2e6e8db8b666b9391b1e0e94cbcf3092c3751c66e41e641715"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RESERVE_RESPONSE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b0e89771e294b0bf8e810a6dfccd553c231f7f2b48d13d9c02a8bedabb11f575"
MODES = ("both", "unfiltered", "month", "quarter", "loose")


def signal(prior: dict | None, local: list[int], peers: list[list[int]]) -> dict | None:
    if not prior or not prior["single"]:
        return None
    complete = len(peers) == 13 and all(len(v) == 3 for v in [local, *peers])
    monthly = median(p[-1] for p in peers) if complete else None
    quarter = median(prod(p) for p in peers) if complete else None
    last = monthly is not None and local[-1] > monthly
    longer = quarter is not None and prod(local) > quarter
    strong = prior["both"]
    return {
        "ticks": local,
        "medians": [monthly, quarter],
        "cut": prior["policy"]["days"][-1],
        "both": strong and last and longer,
        "unfiltered": strong,
        "month": strong and last,
        "quarter": strong and longer,
        "loose": last and longer,
    }


def decisions(history: Calendar, cal: Calendar, w: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    peers = [path(history, k, m, at, 3) for k in PEERS]
    result = {}
    for k, c in w["cities"].items():
        info = signal(c["warning"], path(cal, k, m, at, 3), peers)
        n = c["forecast_pct"]["N"]
        pct = {
            "N": n,
            "B": -n / 2 if info and info["both"] else n,
            "M": c["forecast_pct"]["B"],
        }
        if info and (n >= 0 or info["unfiltered"] != (pct["M"] != n)):
            raise ValueError("inconsistent reserve warning")
        result[k] = {
            "forecast_pct": pct,
            "forecast_sign": {j: direction(v) for j, v in pct.items()},
            "warning": info,
        }
    return result


def shrink(cells: list[dict], model: str) -> dict:
    changes: dict[str, list[float]] = defaultdict(list)
    for c in cells:
        n = c["forecast_pct"]["N"]
        if c["forecast_pct"][model] != n:
            y = c["observed_pct"]
            delta = abs(n / 2 - y) - abs(n - y)
            changes[c["warning"]["cut"]].append(delta)
    parts = {day: fsum(v) / len(cells) for day, v in changes.items()}
    avg = fsum(parts.values())
    return {
        "mae_delta_pp": avg,
        "contribution": parts,
        "drop_best": avg - min([0.0, *parts.values()]),
    }


def review(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    by_cut: Counter[str] = Counter()
    for c in cells:
        v = c["warning"]
        if v and v["both"]:
            by_cut[v["cut"]] += c["observed_sign"]
    return {
        "effects": {m: effect(cells, m) for m in MODES},
        "scores": {j: scores(cells, j) for j in "NBM"},
        "shrink": {j: shrink(cells, j) for j in "MB"},
        "by_cut": dict(by_cut),
        "drop_best": sum(by_cut.values()) - max([0, *by_cut.values()]),
        "months": {
            w["origin"]: paired(list(w["cities"].values()), "B", "N") for w in ws
        },
    }


def focus(ws: list[dict]) -> dict:
    return {
        **overview(ws),
        "pulse": review(ws),
        "spring_cycle": review([w for w in ws if w["origin"].startswith("2015")]),
        "weak_years": review([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(CSV, parent["source_sha256_reserve"])
    _, ref, panels, _, _ = load_inputs()
    history = extend(decode(_verified(EARLY, parent["early_csv_sha256"])), ref, panels)
    prior = {
        (
            w["origin"],
            w["issued_on"],
            w["reference_month"],
            tuple(sorted(w["cities"])),
        ): w
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
    }

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        old = prior.pop(
            (
                w["origin"],
                w["issued_on"],
                w["reference_month"],
                tuple(sorted(w["cities"])),
            )
        )
        calls = decisions(history, cal, old)
        result = {}
        for k, c in w["cities"].items():
            p = old["cities"][k]["forecast_pct"]
            change = p["N"] != p["X"]
            pct = calls[k]["forecast_pct"]
            out = forecast(
                c["forecast_pct"],
                (change or pct["B"] != p["N"], change or pct["M"] != p["N"], change),
                warning=calls[k]["warning"],
            )
            if out["forecast_pct"] != {**p, **pct}:
                raise ValueError("changed control or candidate")
            result[k] = out
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_reserve_response", rule, focus)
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
        "early_csv_sha256",
        "source_sha256_reserve",
        "verified_at_reserve",
    ):
        result[field] = parent[field]
    result["extra"] = {}
    checks = result["checks"]
    for stage, g in result["joint"].items():
        f = g["focus"]
        checks[stage + "_outside_two"] = f["outside_two"]["net"] > 0
        checks[stage + "_vs_unfiltered"] = better(f["pulse"])
        for name in ("primary", "external"):
            panel = result["publication_proxy"][name][stage]
            panel["pulse"] = review(panel["windows"])
        ws = []
        for w in parent["extra"][stage]["windows"]:
            calls = decisions(history, history, w)
            ws.append(
                {**w, "cities": {k: {**c, **calls[k]} for k, c in w["cities"].items()}}
            )
        output: dict = {"windows": ws}
        for key, part in (("main", ws[:9]), ("bridge", ws[9:]), ("full", ws)):
            item = review(part)
            output[key] = item
            e = item["effects"]["both"]
            checks["extra_" + stage + "_" + key] = (
                better(item)
                if key == "main"
                else e["net"] >= 0 and e["mae_delta_pp"] <= 0
            )
        result["extra"][stage] = output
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
