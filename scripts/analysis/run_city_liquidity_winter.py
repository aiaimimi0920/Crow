"""Falsify a delayed local credit rebound by moving votes, never prices, across cities."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import fsum, prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_five_panels import load_inputs
from .run_city_broad_winter import annual, broad
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_LIQUIDITY_WINTER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8f304308ff5d736fceb65f8fbef10b03c5a88b3c5e5cf8daf30c3ceebd612b24"
PARENT = OUTPUT_ROOT / "city-liquidity-delay-20261213-v1.json"
PARENT_SHA = "c9794f9ac9d7b159e893e32640811b92bbe32028781e21ce46bc9028068b9bde"
CITIES = ("北京", "厦门")


def falling(cal: Calendar, k: str, m: date, at: date) -> bool:
    months = [add_months(m, -j) for j in range(12)]
    if months[-1] < min(cal):
        return False
    if any(cal[j][0] > at for j in months):
        raise ValueError("unpublished annual price")
    return prod(round(cal[j][1][k] * 10) for j in months) < 1000**12


def decide(f: dict, c: dict, market: bool, weak: bool) -> dict:
    x = f["B"]
    old = c["forecast_pct"]
    n = old["N"]
    if x != old["X"] or any(f[j] != old[j] for j in "UQTDZ"):
        raise ValueError("changed history")

    def vote(j: int) -> bool | None:
        seq = c["series"]
        return seq[j]["yes"] if seq and seq[j] else None

    delayed = vote(3)
    current = vote(0)
    active = c["eligible"] and delayed is True
    if old["B"] != (-n / 2 if active else n):
        raise ValueError("changed delayed baseline")
    prior = x != n
    out = forecast(
        f,
        (prior or (active and market and weak), prior or (active and market), prior),
        eligible=c["eligible"],
        weak=weak,
        market=market,
        delayed=delayed,
        current=current,
    )
    if out["forecast_pct"]["N"] != n:
        raise ValueError("changed N")
    return out


def permitted(c: dict, mode: str) -> bool:
    return (
        c["eligible"]
        and (mode in ("neither", "local") or c["market"])
        and (mode in ("neither", "market") or c["weak"])
    )


def impact(
    ws: list[dict], city: str, donor: str, mode: str = "both", matched: bool = False
) -> dict:
    changes = []
    blocks: list[list[int]] = []
    err = []
    last = None
    for i, w in enumerate(ws):
        cells = w["cities"]
        c = cells[city]
        if matched and any(cells[k]["delayed"] is None for k in CITIES):
            continue
        if not (
            permitted(c, mode)
            and cells[donor]["current" if mode == "current" else "delayed"]
        ):
            continue
        n, y = c["forecast_pct"]["N"], c["observed_pct"]
        err.append(abs(y + n / 2) - abs(y - n))
        gain = c["observed_sign"]
        changes.append((w["origin"], gain))
        if last is None or i - last >= 6:
            blocks.append([])
        blocks[-1].append(gain)
        last = i
    net = sum(v for _, v in changes)
    return {
        "changes": changes,
        "net": net,
        "wins": sum(v > 0 for _, v in changes),
        "losses": sum(v < 0 for _, v in changes),
        "mae_delta_pp": fsum(err) / len(ws),
        "blocks": [sum(b) for b in blocks],
        "drop_best": net - max([0] + [sum(b) for b in blocks]),
    }


def falsify(ws: list[dict], source: str, other: str) -> dict:
    own = impact(ws, source, source)
    active = {t for t, _ in own["changes"]}
    moved = {}
    matches = {}
    for k in ws[0]["cities"]:
        if k in CITIES:
            continue
        moved[k] = impact(ws, k, source)
        if active:
            hits = [
                w["cities"][k]["observed_sign"]
                for w in ws
                if w["origin"] in active and permitted(w["cities"][k], "both")
            ]
            if len(hits) == len(active):
                matches[k] = sum(hits)
    ties = sum(v >= own["net"] for v in matches.values())
    earlier = impact([w for w in ws if w["origin"] < "2025-12-01"], source, source)
    return {
        "own": own,
        "earlier": earlier,
        "moved": moved,
        "same_month": matches,
        "at_least": ties,
        "other": impact(ws, source, other),
        "local_matched": impact(ws, source, source, matched=True),
        "other_matched": impact(ws, source, other, matched=True),
        "supported": own["drop_best"] > 0
        and earlier["net"] > 0
        and 2 * ties < len(matches),
    }


def focus(ws: list[dict]) -> dict:
    return {
        **overview(ws),
        "transfer": {k: falsify(ws, k, CITIES[1 - i]) for i, k in enumerate(CITIES)},
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    ref = load_inputs()[1]
    old = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= parent["deposit_available_at"][:10]:
            raise ValueError("review acquisition day")
        end, at = date.fromisoformat(m + "-01"), date.fromisoformat(issued)
        market = broad(annual(ref, end, at))
        return {
            k: decide(
                c["forecast_pct"],
                old.pop((t, issued, m, k)),
                market,
                falling(cal, k, end, at),
            )
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_liquidity_winter", rule, focus)
    if old:
        raise ValueError("unused previous forecasts")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    source = "scripts/analysis/run_city_broad_winter.py"
    result["code_sha256"][source] = sha256((ROOT / source).read_bytes()).hexdigest()
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        result["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        local = {}
        for city, name in zip(CITIES, ("primary", "external"), strict=True):
            ws = result["publication_proxy"][name][stage]["windows"]
            local[city] = {
                mode: impact(ws, city, city, mode)
                for mode in ("both", "market", "local", "neither", "current")
            }
            b = local[city]["both"]
            result["checks"][stage + "_" + name + "_local"] = (
                b["net"] >= int(stage == "initial")
                and b["mae_delta_pp"] <= 0
                and g["focus"]["transfer"][city]["supported"]
            )
        g["focus"]["local"] = local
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
