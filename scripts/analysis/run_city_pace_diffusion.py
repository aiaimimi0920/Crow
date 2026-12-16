"""Confirm price deceleration in two disjoint out-of-group peer panels."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_inventory_cover import gates
from .run_city_inventory_pace import events
from .run_city_inventory_pace import focus as pace_focus
from .run_city_rebound_fade import GROUPS, histories
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_PACE_DIFFUSION_PROTOCOL_20261213.md"
PROTOCOL_SHA = "b290610585a437419ec0e4baebe3af97d9625129649379e7e02bb47352643969"
PARENT = OUTPUT_ROOT / "city-inventory-pace-20261213-v1.json"
PARENT_SHA = "c90c3a703b014a04bb45fc5c32ad084800bc9a661365323ffbc58b84d28de58e"


def diffusion(prices: dict, end: date, at: str) -> dict:
    result: dict = {}
    for names, n in zip(GROUPS, (16, 16, 20), strict=True):
        if any(
            end not in prices[name] or str(prices[name][end][0]) > at for name in names
        ):
            return {}
        values = {k: x for name in names for k, x in prices[name][end][1].items()}
        if len(values) != n or result.keys() & values.keys():
            raise ValueError("incomplete or overlapping peer panels")
        group = "+".join(names)
        stats = (
            group,
            sum(v <= 100 for v in values.values()),
            sum(v < 100 for v in values.values()),
            n,
        )
        result.update(dict.fromkeys(values, stats))
    return result


def decide(k: str, f: dict, old: dict, branch: str | None, pool: dict) -> dict:
    x = f["B"]
    prior = old["N"] != x
    early = old["M"] != old["N"]
    new = old["B"] != old["N"]
    if old["X"] != x or any(old[j] != f[j] for j in "UQTDZ") or (new and not early):
        raise ValueError("changed pace benchmark")
    if early and (
        prior
        or not branch
        or x <= 0
        or x != f["Z"]
        or x != f["D"]
        or old["M"] != -x / 2
    ):
        raise ValueError("unexpected additional warning")
    peers = sorted(set(pool.values()) - {pool[k]}) if pool and early else []
    count = sum(2 * flat > n for _, flat, _, n in peers)
    down = sum(2 * neg > n for _, _, neg, n in peers)
    out = forecast(
        f,
        (prior or count == 2, prior or count > 0, prior),
        branch=branch,
        peers=peers,
        strict=down == 2,
        dual=new,
        early=early,
    )
    if out["forecast_pct"]["N"] != old["N"] or old["B"] != (
        old["M"] if new else old["N"]
    ):
        raise ValueError("changed comparison")
    return out


def focus(ws: list[dict]) -> dict:
    extra = []
    for w in ws:
        for c in w["cities"].values():
            if not c["early"]:
                continue
            pct = dict(c["forecast_pct"])
            pct["R"] = -pct["X"] / 2
            pct["P"] = pct["R"] if c["dual"] else pct["N"]
            extra.append(
                {
                    **c,
                    "forecast_pct": pct,
                    "forecast_sign": {k: direction(x) for k, x in pct.items()},
                }
            )
    return {
        **pace_focus(ws),
        "comparisons": {key: paired(extra, "B", key) for key in "PR"},
        "slices": {
            flag: paired([c for c in extra if c[flag]], "B", "N")
            for flag in ("strict", "dual")
        },
        "by_count": {
            str(i): paired(
                [c for c in extra if sum(2 * a > n for _, a, _, n in c["peers"]) == i],
                "R",
                "N",
            )
            for i in range(3)
        },
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    calls = {
        (w["origin"], w["issued_on"], w["reference_month"], k): (
            c["forecast_pct"],
            c["branch"],
        )
        for p in parent["publication_proxy"].values()
        for group in p.values()
        for w in group["windows"]
        for k, c in w["cities"].items()
    }

    def rule(_cal: Calendar, w: dict, _data: dict) -> dict:
        t, issued, m = w["origin"], w["issued_on"], w["reference_month"]
        if issued >= min(
            parent["credit_first_available_day"], parent["inventory_available_at"][:10]
        ):
            raise ValueError("review acquisition clock")
        pool = diffusion(histories(), date.fromisoformat(m + "-01"), issued)
        return {
            k: decide(k, c["forecast_pct"], *calls[t, issued, m, k], pool)
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_pace_diffusion", rule, focus)
    events(doc)
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    for key in ("inventory_available_at", "credit_first_available_day"):
        doc[key] = parent[key]
    return gates(doc)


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
