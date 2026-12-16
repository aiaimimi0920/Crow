"""Falsify upside reversals against a rolling majority from other panels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_registered_volume import CITIES
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_regime import _verified
from .run_city_registered_echo import panel
from .run_city_registered_gz import PRICE, START, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

PARENT = OUTPUT_ROOT / "city-registered-echo-20261213-v1.json"
PARENT_SHA = "4fb06850f6dddc933209ae268da14c837719a0d676e8445ec73118fe01ffb056"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_REGISTERED_TIDE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "15fd58d93d6fa13f1573d2e4a70b94c52e0e9f910bc910f4693f84acf8f1fc89"
DONORS = {"fresh", "wide", "replication"}


def rolls(calls: list[dict], quotes: list[dict], groups: dict, stage: str) -> dict:
    result: dict = {}
    histories: dict = {g: [] for g in sorted(set(groups.values()))}
    pools = {
        g: [k for k, h in groups.items() if h in DONORS and h != g] for g in histories
    }
    for w, q in zip(calls, quotes, strict=True):
        t = w["origin"]
        if t != q["origin"] or w["issued_on"] != (
            t if stage == "I" else q["issued_on"]
        ):
            raise ValueError("misaligned quotes")
        item = {}
        for g, history in histories.items():
            n = len(pools[g])
            direct = [w["cities"][k]["forecast_sign"]["N"] for k in pools[g]]
            raw = [q["cities"][k]["ticks"] for k in pools[g]]
            falls = sum(prod(v[:3] if stage == "I" else v[1:]) < 10**9 for v in raw)
            history.append((direct.count(-1), direct.count(1), falls))
            history = history[-6:]
            if len(history) == 6:
                down, up, local = map(min, zip(*history, strict=True))
                item[g] = {
                    "n": n,
                    "last": direct.count(-1),
                    "down": down,
                    "up": up,
                    "local": local,
                }
        if item:
            result[t] = item
    return result


def decide(c: dict, v: dict) -> dict:
    p = c["forecast_pct"]
    n = p["N"]
    turn = p["price_only"] != n
    active = bool(v)
    majority = active and 2 * v["down"] > v["n"]
    b = turn and n > 0 and majority
    flags = {
        "B": b,
        "M": turn and n > 0 and active and 2 * v["last"] > v["n"],
        "A": n > 0 and p["I"] > 0 and majority,
        "W": b or (turn and n < 0 and active and 2 * v["up"] > v["n"]),
        "omit": b and 2 * (v["down"] - 1) > v["n"] - 1,
        "raw": turn and n > 0 and active and 2 * v["local"] > v["n"],
        "overlap": b and c["flip"],
    }
    pct = {k: -n / 2 if flag else n for k, flag in flags.items()}
    pct.update(N=n, I=p["I"], H=n / 2 if b else n)
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(x) for k, x in pct.items()},
        "flip": b,
        "roll": flags["M"],
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
    }


def subsets(ws: list[dict]) -> dict:
    all_rows = [c for w in ws for c in w["cities"].values()]
    result = {}
    for name, rows in (
        ("all", all_rows),
        ("three", [c for w in ws for k, c in w["cities"].items() if k in CITIES]),
        ("other", [c for w in ws for k, c in w["cities"].items() if k not in CITIES]),
    ):
        result[name] = {
            k: paired(rows, k, "N")
            for k in ("B", "M", "A", "W", "omit", "raw", "overlap")
        }
    return result


def study(parent: dict, price: dict, groups: dict, stage: str) -> dict:
    daily = {w["origin"]: w for w in parent["windows"]}
    panels = {
        name: panel(
            p["windows"],
            price["transfer"]["publication_proxy"][name]["windows"],
            daily,
            stage,
        )
        for name, p in price["publication_proxy"].items()
    }
    quotes = joint(
        {k: p["windows"] for k, p in price["publication_proxy"].items()}, groups
    )
    votes = rolls(joint(panels, groups), quotes, groups, stage)
    for ws in panels.values():
        for w in ws:
            row = votes.get(w["origin"], {})
            w["cities"] = {
                k: decide(c, row.get(groups[k], {})) for k, c in w["cities"].items()
            }
    common = joint(panels, groups)
    reports = {name: summary(ws) for name, ws in {**panels, "joint": common}.items()}
    checks = {
        k + "_" + s: acceptable(reports[k][s], s in ("all", "census"))
        for k in ("primary", "external", "joint")
        for s in ("all", "press", "census", "recent", "weak_years")
    }
    for s, g in parent["extra"].items():
        checks[s] = acceptable(g, False)
    for parts in reports.values():
        for metrics in parts.values():
            metrics["current_majority_triggers"] = metrics.pop("exit_count")
    stable = {k: stability(common, k) for k in "BMAW"}
    checks["events"] = (
        min(
            stable["B"]["first"]["net"],
            stable["B"]["drop_two"],
            stable["B"]["drop_year_window"],
        )
        > 0
    )
    full = reports["joint"]["all"]
    checks["blocks"] = all(
        v["B"]["hit_delta_pp"][0] > 0 for v in full["intervals"].values()
    )
    sc = full["scores"]
    checks["control"] = (
        sc["B"]["hits"] > sc["M"]["hits"] and sc["B"]["mae_pp"] <= sc["M"]["mae_pp"]
    )
    cuts = {
        "prior": subsets([w for w in common if w["origin"] < START]),
        "recent": subsets([w for w in common if w["origin"] >= START]),
    }
    checks["both_periods"] = all(g["all"]["B"]["net"] > 0 for g in cuts.values())
    actions = [
        {"origin": w["origin"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["flip"]
    ]
    return {
        "reports": reports,
        "actions": actions,
        "votes": votes,
        "periods": cuts,
        "extra": parent["extra"],
        "stability": stable,
        "checks": checks,
        "passed": all(checks.values()),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    result = {
        name: study(parent[name], price, parent["groups"], stage)
        for name, stage in (("initial", "I"), ("revision", "N"))
    }
    file = "scripts/analysis/run_city_registered_tide.py"
    return {
        **parent,
        "kind": "city_registered_tide_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        **result,
        "passed": all(r["passed"] for r in result.values()),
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
