"""Replay each archived local credit vote at delays of zero to six origins."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LIQUIDITY_DELAY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "bec35579ecb0e359ee250b06175e95fcf69fddddfc41fc8144309c70f8e18757"
PARENT = OUTPUT_ROOT / "city-local-liquidity-20261213-v1.json"
PARENT_SHA = "c4f3b6727cfb19d7c16f9d9312f4369e35a67c8c5d1951c844e4179324eb17dc"
LAGS = range(7)


def history(ws: list[dict], city: str) -> dict:
    votes: dict[str, dict | None] = {}
    result = {}
    for w in ws:
        t, issued = w["origin"], w["issued_on"]
        if t in votes:
            raise ValueError("duplicate origin")
        s = w["cities"][city]["signal"]
        votes[t] = None
        if s["state"] == "usable":
            if s["last_day"] >= issued:
                raise ValueError("non-public signal")
            votes[t] = {
                "origin": t,
                "issued": issued,
                "end": s["end"],
                "yes": s["ratio"],
            }
        result[t] = [
            votes.get(str(add_months(date.fromisoformat(t), -j))) for j in LAGS
        ]
        if any(v and v["issued"] > issued for v in result[t]):
            raise ValueError("future vote")
    return result


def decide(f: dict, c: dict, series: list | None) -> dict:
    old = c["forecast_pct"]
    x, n = f["B"], old["N"]
    if x != old["X"] or any(f[j] != old[j] for j in "UQTDZ"):
        raise ValueError("changed history")

    def flip(j: int) -> bool:
        return bool(c["eligible"] and series and series[j] and series[j]["yes"])

    prior = n != x
    out = forecast(
        f,
        (prior or flip(3), prior or flip(0), prior),
        series=series,
        eligible=c["eligible"],
    )
    if out["forecast_pct"]["N"] != n or out["forecast_pct"]["M"] != old["B"]:
        raise ValueError("unmatched same-month decision")
    return out


def first(calls: list[dict]) -> dict:
    kept: list[dict] = []
    used = set()
    by_report = []
    for c in calls:
        if not kept or c["origin"] >= str(
            add_months(date.fromisoformat(kept[-1]["origin"]), 6)
        ):
            kept.append(c)
        if c["end"] not in used:
            by_report.append(c)
            used.add(c["end"])
    return {
        "first": sum(c["net"] for c in kept),
        "first_n": len(kept),
        "unique": sum(c["net"] for c in by_report),
        "unique_n": len(by_report),
    }


def audit(ws: list[dict], city: str, lag: int, common: bool) -> dict:
    calls = []
    usable = 0
    for w in ws:
        c = w["cities"][city]
        series = c["series"]
        vote = series[lag]
        if not vote or (common and not all(series)):
            continue
        usable += 1
        if not vote["yes"] or not c["eligible"]:
            continue
        n = c["forecast_pct"]["N"]
        y = c["observed_pct"]
        calls.append(
            {
                "origin": w["origin"],
                "end": vote["end"],
                "source_origin": vote["origin"],
                "net": c["observed_sign"],
                "delta": abs(y + n / 2) - abs(y - n),
            }
        )
    return {
        "n": len(ws),
        "usable": usable,
        "calls": calls,
        "gained": sum(c["net"] > 0 for c in calls),
        "lost": sum(c["net"] < 0 for c in calls),
        "net": sum(c["net"] for c in calls),
        "mae_delta_pp": fsum(c["delta"] for c in calls) / len(ws),
        **first(calls),
    }


def robust(item: dict) -> bool:
    return (
        all(item[k] > 0 for k in ("net", "first", "unique"))
        and item["mae_delta_pp"] <= 0
    )


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    old = {}
    for view in parent["publication_proxy"].values():
        for group in view.values():
            ws = group["windows"]
            histories = {
                k: history(ws, k)
                for k, c in ws[0]["cities"].items()
                if c["signal"] is not None
            }
            for w in ws:
                for k, c in w["cities"].items():
                    old[w["origin"], w["issued_on"], w["reference_month"], k] = (
                        c,
                        histories.get(k, {}).get(w["origin"]),
                    )

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= parent["deposit_available_at"][:10]:
            raise ValueError("review acquisition day")
        return {
            k: decide(c["forecast_pct"], *old.pop((t, issued, m, k)))
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_liquidity_delay", rule, focus)
    if old:
        raise ValueError("unused previous forecasts")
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
    survivors = set(LAGS)
    for stage, g in result["joint"].items():
        result["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        local = {}
        for city, name in (("北京", "primary"), ("厦门", "external")):
            ws = result["publication_proxy"][name][stage]["windows"]
            metrics = {}
            for label, group in (
                ("all", ws),
                ("earlier", [w for w in ws if w["origin"] < "2025-12-01"]),
            ):
                for common in (False, True):
                    items = [audit(group, city, j, common) for j in LAGS]
                    metrics[label + ("_common" if common else "")] = items
                    survivors.intersection_update(j for j in LAGS if robust(items[j]))
            local[city] = metrics
        g["focus"]["local"] = local
    result["robust_delays"] = sorted(survivors)
    result["checks"]["fixed_quarter"] = 3 in survivors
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
