"""Distinguish isolated rebounds from broad recovery, without revising past votes."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from itertools import combinations
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_broad_winter import broad, subset
from .run_city_cycle_stress import breakdown, join
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ISOLATED_REBOUND_PROTOCOL_20261213.md"
PROTOCOL_SHA = "8133138bb402715f2fbd25939f76b0b824edf906c1be497d9bb152f4312ddf71"
PARENT = OUTPUT_ROOT / "city-broad-winter-20261213-v1.json"
PARENT_SHA = "592a7ca01d94b8f3a91332f2ba4a64763a0b8ff9a6c29b6b0a9ff7c38b9f06d4"
PANELS = {
    "main": ("primary", "external"),
    "replication": ("replication",),
    "fresh": ("fresh",),
    "wide": ("wide",),
}


def peers(proxy: dict, stage: str) -> dict:
    groups: dict[str, dict] = {}
    for panel, p in proxy.items():
        for w in p[stage]["windows"][-156:]:
            groups.setdefault(w["origin"], {})[panel] = w
    return groups


def votes(batches: dict, w: dict) -> dict:
    out = {}
    for name, panels in PANELS.items():
        rows = [batches[p] for p in panels]
        if any(
            r["issued_on"] > w["issued_on"]
            or r["reference_month"] != w["reference_month"]
            or r["origin"] != w["origin"]
            for r in rows
        ):
            continue
        out[name] = {
            k: c["forecast_sign"]["X"] for r in rows for k, c in r["cities"].items()
        }
    return out


def isolated(group: dict[str, int], city: str) -> bool:
    signs = [v for k, v in group.items() if k != city]
    return 2 * signs.count(1) < len(signs)


def decide(f: dict, k: str, pool: dict, annual: int | None) -> dict:
    eligible = annual is not None and direction(f["B"]) > 0 and "main" in pool
    weak = annual is not None and annual < 1000**12
    alone = {name: isolated(g, k) for name, g in pool.items()}
    rare = eligible and alone["main"]
    return forecast(
        f,
        (rare and weak, rare, eligible and weak),
        isolated=alone,
        annual_product=annual,
    )


def transfer(cells: list[dict], name: str) -> dict:
    picked = [
        c
        for c in cells
        if c["forecast_sign"]["N"] < 0 < c["forecast_sign"]["X"]
        and c["isolated"].get(name)
    ]
    return paired(picked, "N", "X")


def summarize(ws: list[dict]) -> dict:
    cells = [c for w in ws for c in w["cities"].values()]
    years = {
        y: subset([w for w in ws if w["origin"][:4] == y])
        for y in sorted({w["origin"][:4] for w in ws})
    }
    full = subset(ws)
    omit = {
        a + "/" + b: full["B"]["net"] - years[a]["B"]["net"] - years[b]["B"]["net"]
        for a, b in combinations(years, 2)
    }
    variants = {name: transfer(cells, name) for name in PANELS}
    if any(variants["main"][h] != full["B"][h] for h in ("gained", "lost", "net")):
        raise ValueError("unmatched transfer")
    return {
        "years": years,
        "omit_two": omit,
        "all": full,
        "weak": subset(ws[-52:-4]),
        "recent": subset(ws[-70:]),
        "cities": {k: subset(ws, (k,)) for k in TRAIN_CITIES},
        "transfer": variants,
        "stress": breakdown(ws, "X"),
    }


def build() -> dict:
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in parent["code_sha256"].items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    groups = {
        stage: peers(parent["publication_proxy"], stage)
        for stage in ("initial", "revision")
    }

    def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        stage = "initial" if t == w["issued_on"] else "revision"
        if not broad(parent["annual_declines"][stage][t]):
            return {
                k: decide(c["forecast_pct"], k, {}, None)
                for k, c in w["cities"].items()
            }
        m = date.fromisoformat(w["reference_month"] + "-01")
        history = [add_months(m, j) for j in range(-11, 1)]
        if any(str(cal[h][0]) > w["issued_on"] for h in history):
            raise ValueError("unavailable local observation")
        batch = groups[stage][t]
        pool = votes(batch, w)
        return {
            k: decide(
                c["forecast_pct"],
                k,
                pool,
                prod(round(cal[h][1][k] * 10) for h in history),
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_isolated_rebound", rule, summarize)
    for stage in ("initial", "revision"):
        for w in join(doc["publication_proxy"], stage):
            for r in groups[stage][w["origin"]].values():
                for k, c in r["cities"].items():
                    if w["cities"][k]["forecast_pct"]["X"] != c["forecast_pct"]["X"]:
                        raise ValueError("changed reference forecast")
    doc["code_sha256"].update(parent["code_sha256"])
    doc["inputs"][PARENT.name] = PARENT_SHA
    f = doc["joint"]["initial"]["focus"]
    checks = doc["checks"]
    checks["any_two"] = min(f["omit_two"].values()) > 0
    checks["split"] = f["stress"]["split"]["net"] > 0
    checks["transfer"] = all(
        v["net"] > 0 and v["lost"] == 0 for v in f["transfer"].values()
    )
    return {**doc, "passed": all(checks.values())}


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
