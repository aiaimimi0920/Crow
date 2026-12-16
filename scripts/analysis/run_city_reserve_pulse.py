"""Cross-check improving resale breadth against dated reserve-requirement cuts."""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_direction_metrics import scores
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_early_cross_source import CSV as EARLY
from .city_reversal_metrics import paired
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified
from .run_city_repeat_warning import effect

CSV = ROOT / "docs/analysis/six-month/CITY_RESERVE_PULSE_SOURCES_20261213.csv"
CSV_SHA = "4861fc1b10c0c71ea846212007a5f1b99c0dcb3b57d2dbfbdbccd17df1fe38af"
PARENT = OUTPUT_ROOT / "city-early-cross-20261213-v1.json"
PARENT_SHA = "54306decc693735f316aee53c9322d9cf7a236801549a5244dcb6cf005203df9"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RESERVE_PULSE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "34b7756f41dec62dec02cb9d5a1925342f9bddf870521a4e6109f89a7ee1e4f3"
MODES = ("both", "single", "trend", "cuts", "twice", "expanded")


def policy(rows: list[dict], month: str, issued: str) -> dict:
    m = date.fromisoformat(month + "-01")
    start = str(add_months(m, -5))[:7]
    active = [
        r
        for r in rows
        if start <= r["effective"][:7] <= month
        and max(r["public_by"], r["effective"]) < issued
    ]
    broad = [r for r in active if r["scope"] == "broad"]
    return {
        "days": [r["effective"] for r in broad],
        "bp": sum(int(r["cut_bp"]) for r in broad),
        "all_count": len(active),
        "all_bp": sum(int(r["cut_bp"]) for r in active),
    }


def signal(c: dict, info: dict) -> dict | None:
    if c["forecast_sign"]["N"] != -1 or not c["warning"]:
        return None
    net = [up - down for down, up in c["warning"]["votes"]]
    trend = net[0] < 0 and net[0] < net[1] < net[2]
    count = len(info["days"])
    cuts = count >= 2 and info["bp"] >= 100
    return {
        "policy": info,
        "net": net,
        "trend": trend,
        "cuts": cuts,
        "single": trend and count >= 1,
        "twice": trend and count >= 2,
        "expanded": trend and info["all_count"] >= 2 and info["all_bp"] >= 100,
        "both": trend and cuts,
    }


def extra(w: dict, rows: list[dict]) -> dict:
    info = policy(rows, w["reference_month"], w["issued_on"])
    cells = {}
    for k, c in w["cities"].items():
        flags = signal(c, info)
        n = c["forecast_pct"]["N"]
        pct = {
            "N": n,
            "B": -n / 2 if flags and flags["both"] else n,
            "M": -n / 2 if flags and flags["single"] else n,
        }
        cells[k] = {
            **c,
            "forecast_pct": pct,
            "forecast_sign": {j: direction(v) for j, v in pct.items()},
            "warning": flags,
        }
    return {**w, "cities": cells}


def review(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    by_cut: Counter[str] = Counter()
    months = {}
    first = []
    last: dict[str, int] = {}
    for i, w in enumerate(ws):
        months[w["origin"]] = paired(list(w["cities"].values()), "B", "N")
        for k, c in w["cities"].items():
            v = c["warning"]
            if not v or not v["both"]:
                continue
            by_cut[v["policy"]["days"][-1]] += c["observed_sign"]
            if i - last.get(k, -6) >= 6:
                first.append(c)
            last[k] = i
    return {
        "effects": {m: effect(cells, m) for m in MODES},
        "scores": {j: scores(cells, j) for j in "NBM"},
        "by_side": {
            str(s): paired([c for c in cells if c["observed_sign"] == s], "B", "N")
            for s in (-1, 1)
        },
        "first": paired(first, "B", "N"),
        "by_cut": dict(by_cut),
        "months": months,
        "drop_best": sum(by_cut.values()) - max([0, *by_cut.values()]),
    }


def focus(ws: list[dict]) -> dict:
    return {
        **overview(ws),
        "pulse": review(ws),
        "weak_years": review([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
    }


def better(stats: dict) -> bool:
    s = stats["scores"]
    return stats["drop_best"] > 0 and all(
        s["B"]["hits"] > s[k]["hits"] and s["B"]["mae_pp"] <= s[k]["mae_pp"]
        for k in "NM"
    )


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    _verified(EARLY, parent["early_csv_sha256"])
    rows = list(
        csv.DictReader(_verified(CSV, CSV_SHA).decode().splitlines(), strict=True)
    )
    prior = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        origin, issued, month = w["origin"], w["issued_on"], w["reference_month"]
        if any(issued >= r["verified_at"][:10] for r in rows):
            raise ValueError("review acquisition date")
        pol = policy(rows, month, issued)
        result = {}
        for k, c in w["cities"].items():
            old = prior.pop((origin, issued, month, k))
            info = signal(old, pol)
            p = old["forecast_pct"]
            change = p["N"] != p["X"]
            flags = info or {}
            out = forecast(
                c["forecast_pct"],
                (
                    change or flags.get("both", False),
                    change or flags.get("single", False),
                    change,
                ),
                warning=info,
            )
            if any(out["forecast_pct"][j] != p[j] for j in "UQTDZXN"):
                raise ValueError("changed control")
            result[k] = out
        return result

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_reserve_pulse", rule, focus)
    if prior:
        raise ValueError("unmatched prior predictions")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    result["source_sha256_reserve"] = CSV_SHA
    result["verified_at_reserve"] = max(r["verified_at"] for r in rows)
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
        "early_csv_sha256",
    ):
        result[field] = parent[field]
    result["extra"] = {}
    checks = result["checks"]
    for stage, g in result["joint"].items():
        f = g["focus"]
        checks[stage + "_outside_two"] = f["outside_two"]["net"] > 0
        checks[stage + "_vs_single"] = better(f["pulse"])
        for name in ("primary", "external"):
            panel = result["publication_proxy"][name][stage]
            panel["pulse"] = review(panel["windows"])
        ws = [extra(w, rows) for w in parent["extra"][stage]["windows"]]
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
