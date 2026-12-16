"""Transfer a locked transition test across disjoint city voter panels."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_PEER_TRANSFER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a927bdeeced649b178c5845b00bcdac32e2770d360a86589d6c6baa09ccdff8a"
LEDGER = OUTPUT_ROOT / "city-peer-transition-20261213-v1.json"
LEDGER_SHA = "bded0b1418baf4125372fe8eb671e5d03801f22f71d20998b45aa3f5aefea0fa"
SOURCES = {"P": PRIMARY, "R": ("replication",), "F": ("fresh",), "W": ("wide",)}


def transition(history: list[dict], voters: set[str], s: int) -> bool:
    n = len(voters)
    if not s or len(history) < 6:
        return False

    def count(i: int, side: int) -> int:
        return sum(history[i][k] == side for k in voters)

    if any(2 * count(i, s) <= n for i in range(3)):
        return False
    now = count(-1, -s)
    return 2 * now > n and 4 * (now - count(2, -s)) >= n


def decide(c: dict, k: str, history: list[dict], pools: dict, local: int) -> dict:
    pct = {a: c["forecast_pct"][a] for a in "UZ"}
    z = pct["Z"]
    s = direction(z)
    eligible = local * s <= 0 and z == c["forecast_pct"]["D"]
    for key, voters in pools.items():
        enabled = eligible and transition(history, voters - {k}, s)
        pct[key] = -z / 2 if enabled else z
    if pct["P"] != c["forecast_pct"]["B"]:
        raise ValueError("failed to reconstruct original transition")
    return {
        "forecast_pct": pct,
        "forecast_sign": {a: direction(v) for a, v in pct.items()},
        "observed_sign": c["observed_sign"],
        "observed_pct": c["observed_pct"],
    }


def replay(proxy: dict, stage: str, prices: dict[str, Calendar]) -> tuple[list, dict]:
    groups = {
        name: set(p[stage]["windows"][-156]["cities"]) for name, p in proxy.items()
    }
    pools = {
        k: set().union(*(groups[g] for g in names)) for k, names in SOURCES.items()
    }
    if [len(v) for v in pools.values()] != [16, 8, 8, 20]:
        raise ValueError("incorrect peer pool")
    rows = []
    history: list[dict] = []
    for i, w in enumerate(join(proxy, stage), -156):
        history.append({k: c["forecast_sign"]["Z"] for k, c in w["cities"].items()})
        cells = {}
        for name, p in proxy.items():
            a = p[stage]["windows"][i]
            month = date.fromisoformat(a["reference_month"] + "-01")
            day, values = prices[name][month]
            if str(day) > a["issued_on"] or a["cities"].keys() != groups[name]:
                raise ValueError("changed roster or unpublished price")
            for k, c in a["cities"].items():
                cells[k] = decide(c, k, history[-6:], pools, direction(values[k] - 100))
        rows.append({"origin": w["origin"], "cities": cells})
    return rows, {
        **{k: groups[k] for k in PRIMARY},
        "combined": pools["P"],
        "joint": set().union(*pools.values()),
    }


def stats(rows: list[dict]) -> dict:
    g = summarize(rows, tuple(k + "-Z" for k in SOURCES))
    kept = []
    events: dict[str, dict[str, str]] = {}
    overlap: dict[str, list] = {"all": [], "original_only": []}
    for w in rows:
        day = w["origin"]
        if day[:4] not in ("2014", "2021"):
            kept.extend(w["cities"].values())
        for city, c in w["cities"].items():
            f = c["forecast_sign"]
            changed = "".join(k for k in SOURCES if f[k] != f["Z"])
            if changed:
                events.setdefault(day, {})[city] = changed
                if changed == "P":
                    overlap["original_only"].append(c)
                elif len(changed) == len(SOURCES):
                    overlap["all"].append(c)
    return {
        **g,
        "events": events,
        "without_both": {k: paired(kept, k, "Z") for k in SOURCES},
        "overlap": {k: paired(cs, "P", "Z") for k, cs in overlap.items()},
    }


def gates(result: dict) -> dict:
    checks = {}
    for stage, panels in result.items():
        for name in (*PRIMARY, "joint"):
            g = panels[name]["all"]
            for k in SOURCES:
                key = k + "-Z"
                if k != "P":
                    v = g["pairs"][key]
                    checks[f"{stage}_{name}_{k}"] = (
                        v["net"] >= int(stage == "initial")
                        and v["mae_delta_pp"] <= EPSILON_PP
                        and all(g["by_truth"][s][key]["net"] >= 0 for s in ("-1", "1"))
                        and g["scores"][k]["directional_n"]
                        >= g["scores"]["Z"]["directional_n"]
                    )
                if stage == "initial" and name == "joint":
                    checks[k + "_stable"] = g["without_both"][k]["net"] > 0 and all(
                        a[key]["hit_delta_pp"][0] > 0 for a in g["intervals"].values()
                    )
    return checks


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _ = inputs()
    if any(
        meta[k] != parent[k] for k in ("first_retrieval", "retrieval", "source_sha256")
    ):
        raise ValueError("changed clock")
    for path, h in parent["code_sha256"].items():
        _verified(ROOT / path, h)
    for path, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / path, h)
    meta["inputs"] = {**parent["inputs"], LEDGER.name: LEDGER_SHA}
    code = parent["code_sha256"].copy()
    path = "scripts/analysis/run_city_peer_transfer.py"
    code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    result: dict = {}
    for stage in ("initial", "revision"):
        rows, groups = replay(parent["publication_proxy"], stage, prices)
        result[stage] = {}
        for name, keys in groups.items():
            sliced = [
                {
                    "origin": w["origin"],
                    "cities": {k: c for k, c in w["cities"].items() if k in keys},
                }
                for w in rows
            ]
            result[stage][name] = {"all": stats(sliced), "recent": stats(sliced[-70:])}
    checks = gates(result)
    return {
        **meta,
        "kind": "resale_peer_transfer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "sources": SOURCES,
        "publication_proxy": result,
        "checks": checks,
        "passed": all(checks.values()),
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
