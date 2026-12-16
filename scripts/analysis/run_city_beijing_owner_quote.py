"""Paired, catalog-date-only experiment with Beijing weekly owner quotes."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from math import fsum

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_local_liquidity import focus as overview
from .run_city_regime import _verified

PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_BEIJING_OWNER_QUOTE_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "7fb99dcb8743e50ae745b6ac978a99d1dcc6c87c9bdee45039d9fc62bcc33af0"
SOURCE = ROOT / "docs/analysis/six-month/CITY_BEIJING_OWNER_QUOTE_SOURCES_20261213.csv"
SOURCE_SHA = "a8fd546732900b6c02605c83bcc01737beb7f74325f72625f7bce972a36f8e6c"
PARENT = OUTPUT_ROOT / "city-liquidity-winter-20261213-v1.json"
PARENT_SHA = "66eb1956d5d3b3c9d2a40bd587a1704562b6f4940f7c40a2da1cc4e9e1d1a0f4"
START = "2020-01-12"
END = "2022-07-12"
MODES = ("both", "quote", "units", "unconfirmed", "fresh", "delayed")
DAY = timedelta(days=1)
MONTH = timedelta(weeks=4)


def load() -> dict[date, dict]:
    weeks = {}
    for row in csv.DictReader(_verified(SOURCE, SOURCE_SHA).decode().splitlines()):
        end, listed, checked = (
            date.fromisoformat(row[k]) for k in ("end", "listed", "checked_on")
        )
        if (
            end in weeks
            or end.weekday() != 6
            or not end <= listed <= checked
            or str(checked) != "2026-12-13"
        ):
            raise ValueError("invalid catalog date")
        entry: dict = {"listed": listed, "available": max(listed, end + DAY)}
        if row["cover"]:
            cover = date.fromisoformat(row["cover"])
            generated = datetime.fromisoformat(row["generated"])
            if not (
                end < cover <= end + 7 * DAY
                and generated.date() == checked
                and generated.utcoffset() == timedelta(hours=8)
                and re.fullmatch("[0-9a-f]{64}", row["preview_sha256"])
                and 0 < int(row["quote_bp"]) < 10000
                and int(row["units"]) > 0
            ):
                raise ValueError("invalid preview")
            entry.update(
                available=max(cover, listed),
                units=int(row["units"]),
                quote=int(row["quote_bp"]),
                checked=checked,
            )
        weeks[end] = entry
    return weeks


def signal(weeks: dict[date, dict], at: date) -> dict:
    # Select by directory first; late cover or missing older week never leads
    # to choosing a different pair after seeing the measurements.
    end = max(
        (
            d
            for d, v in weeks.items()
            if at - MONTH <= d and d + DAY < at and v["listed"] < at
        ),
        default=None,
    )
    if not end:
        return {"state": "no_recent_week"}
    old = end - MONTH
    selected = {"end": str(end), "prior": str(old)}
    if old not in weeks:
        return {**selected, "state": "missing_pair"}
    a, b = weeks[old], weeks[end]
    if "checked" not in a or "checked" not in b:
        raise ValueError("missing selected preview")
    ready = max(a["available"], b["available"])
    if ready >= at:
        return {**selected, "state": "late"}
    diff = b["quote"] - a["quote"]
    units = b["units"] - a["units"]
    return {
        **selected,
        "state": "proxy",
        "proxy_day": str(ready),
        "age": (at - end).days,
        "actual_available": max(a["checked"], b["checked"]) < at,
        "delayed": ready + 7 * DAY < at,
        "quote_bp": diff,
        "unit_delta": units,
        "quote": int(diff > 1) - int(diff < -1),
        "units": int(units > 0) - int(units < 0),
    }


def votes(info: dict | None, side: int) -> dict:
    if not side or not info or info["state"] != "proxy":
        return {}
    quote = side == -info["quote"]
    units = side == -info["units"]
    return {
        "quote": quote,
        "units": units,
        "both": quote and units,
        "unconfirmed": quote and not units,
        "fresh": quote and units and info["age"] <= 14,
        "delayed": quote and units and info["delayed"],
    }


def decide(f: dict, prior: dict, info: dict | None) -> dict:
    x, n = f["B"], prior["N"]
    if prior["X"] != x or any(prior[k] != f[k] for k in "UQTDZ"):
        raise ValueError("changed base")
    permitted = n == x == f["Z"] == f["D"]
    flags = votes(info, direction(n) if permitted else 0)
    out = forecast(
        f,
        (
            x != n or flags.get("both", False),
            x != n or flags.get("quote", False),
            x != n,
        ),
        weekly=info,
        votes=flags,
    )
    if out["forecast_pct"]["N"] != n:
        raise ValueError("changed control")
    return out


def effect(ws: list[dict], mode: str) -> dict:
    last = None
    errors = []
    calls = []
    blocks: list[int] = []
    for i, w in enumerate(ws):
        c = w["cities"]["北京"]
        if not c["votes"].get(mode):
            continue
        n, y = c["forecast_pct"]["N"], c["observed_pct"]
        gain = -direction(n) * c["observed_sign"]
        calls.append([w["origin"], c["observed_sign"], gain])
        errors.append(abs(y + n / 2) - abs(y - n))
        if last is None or i - last >= 6:
            blocks.append(0)
        blocks[-1] += gain
        last = i
    return {
        "changes": calls,
        "n": len(ws),
        "net": sum(blocks),
        "mae_delta_pp": fsum(errors) / len(ws),
        "drop_best": sum(blocks) - max([0] + blocks),
        "by_side": {
            str(side): sum(v for _, s, v in calls if s == side) for side in (-1, 1)
        },
    }


def ordering(ws: list[dict]) -> dict:
    points = [w["cities"]["北京"] for w in ws if w["cities"]["北京"]["votes"]]
    result = {}
    for field in ("quote_bp", "unit_delta"):
        ups, downs = (
            [c["weekly"][field] for c in points if c["observed_sign"] == s]
            for s in (1, -1)
        )
        count = len(ups) * len(downs)
        result[field] = {
            "up": len(ups),
            "down": len(downs),
            "pairs": count,
            "auc": sum((a > b) + 0.5 * (a == b) for a in ups for b in downs) / count
            if count
            else None,
        }
    return result


def focus(ws: list[dict]) -> dict:
    local = [w for w in ws if START <= w["origin"] <= END]
    if len(local) != 31:
        raise ValueError("shifted horizon")
    effects = {
        key: {mode: effect(group, mode) for mode in MODES}
        for key, group in (("all", local), ("early", local[:18]), ("late", local[18:]))
    }
    return {
        **overview(ws),
        "weekly": effects,
        "ordering": ordering(local),
        "verified_pairs": sum(
            w["cities"]["北京"]["weekly"].get("actual_available", False) for w in local
        ),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    weeks = load()
    prior = {
        (w["origin"], w["issued_on"], w["reference_month"], k): c["forecast_pct"]
        for view in parent["publication_proxy"].values()
        for group in view.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        return {
            k: decide(
                c["forecast_pct"],
                prior.pop((t, issued, m, k)),
                signal(weeks, date.fromisoformat(t))
                if k == "北京" and START <= t <= END
                else None,
            )
            for k, c in w["cities"].items()
        }

    result = replay(PROTOCOL, PROTOCOL_SHA, "run_city_beijing_owner_quote", rule, focus)
    if prior:
        raise ValueError("unmatched prior predictions")
    events(result)
    for field in ("inputs", "code_sha256"):
        result[field].update(parent[field])
    result["inputs"][PARENT.name] = PARENT_SHA
    result["code_sha256"][SOURCE.relative_to(ROOT).as_posix()] = SOURCE_SHA
    result["weekly_checked_on"] = "2026-12-13"
    result["weekly_clock"] = "directory_and_cover_only"
    result["checks"]["historical_weekly_vintage_verified"] = False
    for field in (
        "deposit_available_at",
        "saving_first_available_at",
        "inventory_available_at",
        "credit_first_available_day",
    ):
        result[field] = parent[field]
    for stage, g in result["joint"].items():
        result["checks"][stage + "_outside_two"] = g["focus"]["outside_two"]["net"] > 0
        local = g["focus"]["weekly"]
        for period, stats in local.items():
            b = stats["both"]
            result["checks"][stage + "_" + period + "_local"] = (
                b["net"] > 0 and b["mae_delta_pp"] <= 0
            )
        result["checks"][stage + "_drop_best"] = local["all"]["both"]["drop_best"] > 0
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
