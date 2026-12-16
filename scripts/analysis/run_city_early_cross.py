"""Evaluate the breadth crossing without recycling the added early rows as training."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import scores
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_early_cross_source import CSV, EXTRA, PEERS, PROTOCOL, PROTOCOL_SHA, decode
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified
from .run_city_repeat_warning import effect, path

CSV_SHA = "cc8887b0e49fea235494e2cb09b24518b32a0a49be9a5794496be8ef67992aeb"
PARENT = OUTPUT_ROOT / "city-warning-shuffle-20261213-v1.json"
PARENT_SHA = "0d7a57b01da739455223d9ea8f627e50a9e21fbd2ce16440dfd3398d1b286243"
MODES = ("both", "cross", "lost", "steady")


def extend(early: Calendar, ref: Calendar, panels: dict) -> Calendar:
    combined = early.copy()
    for m, (at, prices) in ref.items():
        if m in combined:
            raise ValueError("overlapping history")
        cells = {k: prices[k] for k in PEERS}
        if m <= date(2013, 10, 1):
            for cal in panels.values():
                if cal[m][0] != at:
                    raise ValueError("misaligned public day")
                cells.update({k: v for k, v in cal[m][1].items() if k in EXTRA})
            if len(cells) != len(PEERS) + len(EXTRA):
                raise ValueError("incomplete bridge")
        combined[m] = (at, cells)
    return combined


def cold(ticks: list[int]) -> float:
    x = (prod(ticks) - 10**9) / 10**7
    return -x / 2 if x * (ticks[-1] - 1000) < 0 else x


def breadth(cal: Calendar, m: date, at: date) -> list[list[int]]:
    series = [path(cal, k, m, at, 3) for k in PEERS]
    if not all(series):
        raise ValueError("missing reference observation")
    return [
        [sum(v > 1000 for v in x), sum(v < 1000 for v in x)]
        for x in zip(*series, strict=True)
    ]


def signal(net: list[list[int]], ticks: list[int], n: float) -> dict | None:
    s = direction(n)
    if not s:
        return None
    votes = [x if s > 0 else x[::-1] for x in net]
    left, right = votes[-1]
    was = min(x[0] for x in votes[:2]) >= 7
    cross = was and left <= right
    slow = s * (ticks[2] ** 2 - ticks[0] * ticks[1]) < 0
    return {
        "votes": votes,
        "ticks": ticks,
        "cross": cross,
        "both": cross and slow,
        "lost": was and left < 7 and slow,
        "steady": cross and not slow,
    }


def extra_window(cal: Calendar, w: dict, stage: str) -> dict:
    origin = date.fromisoformat(w["origin"])
    t = origin.replace(day=1)
    m = add_months(t, -2 if stage == "initial" else -1)
    at = origin if stage == "initial" else cal[m][0]
    if (
        str(at) != w["issued_on"]
        or str(m)[:7] != w["reference_month"]
        or max(k for k, (day, _) in cal.items() if day <= at) != m
    ):
        raise ValueError("changed early clock")
    net = breadth(cal, m, at)
    cells = {}
    for k in EXTRA:
        ticks = path(cal, k, m, at, 3)
        n = cold(ticks)
        info = signal(net, ticks, n)
        pct = {"N": n}
        for key, mode in zip("BMDS", MODES, strict=True):
            pct[key] = -n / 2 if info and info[mode] else n
        cells[k] = {
            "forecast_pct": pct,
            "forecast_sign": {k: direction(v) for k, v in pct.items()},
            "warning": info,
        }
    end = add_months(t, 6)
    for k, c in cells.items():
        y = path(cal, k, end, cal[end][0], 6)
        if not y or cal[add_months(t, 1)][0] <= at:
            raise ValueError("invalid outcome window")
        value = (prod(y) - 10**18) / 10**16
        c.update(observed_pct=value, observed_sign=direction(value))
    return {
        "origin": str(origin),
        "issued_on": str(at),
        "reference_month": str(m)[:7],
        "label_ready": str(cal[end][0]),
        "cities": cells,
    }


def compare(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    return {mode: effect(cells, mode) for mode in MODES}


def report(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    first = []
    last: dict[str, int] = {}
    for i, w in enumerate(ws):
        for k, c in w["cities"].items():
            if c["forecast_sign"]["N"] == c["forecast_sign"]["B"]:
                continue
            if i - last.get(k, -6) >= 6:
                first.append(c)
            last[k] = i
    return {
        "scores": {k: scores(cells, k) for k in "NBMDS"},
        "effects": compare(ws),
        "by_side": {
            str(s): paired([c for c in cells if c["observed_sign"] == s], "B", "N")
            for s in (-1, 1)
        },
        "first": paired(first, "B", "N"),
        "omit": {
            w["origin"]: paired(
                [c for v in ws if v is not w for c in v["cities"].values()], "B", "N"
            )["net"]
            for w in ws
        },
    }


def focus(ws: list[dict]) -> dict:
    return {
        **overview(ws),
        "warnings": compare(ws),
        "weak_years": compare([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
    }


def decide(f: dict, old: dict, info: dict | None) -> dict:
    prior = old["forecast_pct"]
    changed = prior["N"] != prior["X"]
    flags = info or {}
    out = forecast(
        f,
        (
            changed or flags.get("both", False),
            changed or flags.get("cross", False),
            changed,
        ),
        warning=info,
    )
    if any(out["forecast_pct"][j] != prior[j] for j in "UQTDZXN"):
        raise ValueError("changed control")
    return out


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _, ref, panels, _, _ = load_inputs()
    history = extend(decode(_verified(CSV, CSV_SHA)), ref, panels)
    prior = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        origin, issued, month = w["origin"], w["issued_on"], w["reference_month"]
        m = date.fromisoformat(month + "-01")
        at = date.fromisoformat(issued)
        net = breadth(history, m, at)
        result = {}
        for k, c in w["cities"].items():
            old = prior.pop((origin, issued, month, k))
            p = old["forecast_pct"]
            ticks = path(cal, k, m, at, 3)
            if origin < "2013-05" and abs(cold(ticks) - p["N"]) > 1e-10:
                raise ValueError("unmatched cold rule")
            info = (
                signal(net, ticks, p["N"])
                if p["N"] == p["X"] == p["Z"] == p["D"]
                else None
            )
            result[k] = decide(c["forecast_pct"], old, info)
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_early_cross", rule, focus)
    if prior:
        raise ValueError("unmatched base rows")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    for name in ("city_early_cross_source", "city_path_history"):
        file = f"scripts/analysis/{name}.py"
        result["code_sha256"][file] = sha256((ROOT / file).read_bytes()).hexdigest()
    result["early_csv_sha256"] = CSV_SHA
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    result["extra"] = {}
    checks = result["checks"]
    for stage, g in result["joint"].items():
        f = g["focus"]
        checks[stage + "_outside_two"] = f["outside_two"]["net"] > 0
        for name in ("primary", "external", "joint"):
            panel = result["publication_proxy"][name][stage] if name != "joint" else g
            if name != "joint":
                panel["warnings"] = compare(panel["windows"])
            s = panel["all"]["scores"]
            checks[name + "_" + stage + "_vs_cross"] = (
                s["B"]["hits"] > s["M"]["hits"] and s["B"]["mae_pp"] <= s["M"]["mae_pp"]
            )
        primary = result["publication_proxy"]["primary"][stage]
        ws = [extra_window(history, w, stage) for w in primary["windows"][:19]]
        output = {"windows": ws, "primary_early": compare(primary["windows"][:19])}
        for key, part in (("main", ws[:9]), ("bridge", ws[9:]), ("full", ws)):
            item = report(part)
            output[key] = item
            e = item["effects"]["both"]
            checks["extra_" + stage + "_" + key] = (
                e["net"] >= int(key != "bridge") and e["mae_delta_pp"] <= 0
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
