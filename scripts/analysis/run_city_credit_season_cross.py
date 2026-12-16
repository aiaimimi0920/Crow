"""Compare raw and year-matched household loan reversals at identical origins."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_contract_finance import credit
from .city_direction import direction
from .city_paired_study import summarize
from .run_city_buyer_funds import advance_gate
from .run_city_contract_crossing import BALANCES, BASE, SZ
from .run_city_cycle_stress import join
from .run_city_local_liquidity import CUTS
from .run_city_regime import _verified

PARENT = OUTPUT_ROOT / "city-xiamen-crossing-20261213-v1.json"
PARENT_SHA = "bd1ade4236fdfcb195663082885f686e83ebc0ebdabffb84ac65dd71c241b051"
PROTOCOL = (
    ROOT / "docs/analysis/six-month/CITY_CREDIT_SEASON_CROSS_PROTOCOL_20261213.md"
)
PROTOCOL_SHA = "3ddb011af10af609d67bb0cfb5e83fe47b7781490ae2ba5fbc7fb875c3c7b314"
ARMS = "BRLCFA"
PAIRS = tuple(k + "-N" for k in ARMS) + ("B-R", "B-L")


def side(bounds: list[int]) -> int:
    low, high = bounds
    return int(low > 0) - int(high < 0)


def switch(a: list[int], b: list[int]) -> int:
    return side(b) if side(a) * side(b) == -1 else 0


def signal(data: dict, city: str, origin: str, at: str) -> dict:
    first = date.fromisoformat(origin).replace(day=1)
    if not origin <= at < str(add_months(first, 1)):
        raise ValueError("unexpected credit decision date")
    ms = [str(add_months(first, j))[:7] for j in range(-20, -1)]
    current = credit(data, city, ms[-7:], at)
    info = {"votes": dict.fromkeys(ARMS, 0), "current": current, "end": ms[-1]}
    if current["state"] != "usable":
        return {**info, "state": "current_" + current["state"]}
    raw = switch(current["before"], current["after"])
    info["votes"]["A"] = raw
    if any(ms[0] < cut <= ms[-1] for cut in CUTS.get(city, ())):
        return {**info, "state": "annual_scope"}
    year = credit(data, city, ms[:7], at)
    if year["state"] != "usable":
        return {**info, "state": "prior_gap"}
    complete = all(
        m in data
        and data[m]["public_by_day"] < at
        and (city != "深圳" or data[m]["state"] == "usable")
        for m in ms
    )
    diff = {
        q: [current[q][0] - year[q][1], current[q][1] - year[q][0]]
        for q in ("before", "after")
    }
    vote = switch(diff["before"], diff["after"])
    info["votes"].update(
        B=vote,
        R=raw,
        L=side(diff["after"]),
        C=vote if raw == vote else 0,
        F=vote if complete else 0,
    )
    return {**info, "state": "usable", "year": year, "complete": complete, "diff": diff}


def call(c: dict, info: dict | None) -> dict:
    n = c["forecast_pct"]["N"]
    votes = info["votes"] if info else {}
    p = {k: -n / 2 if direction(n) * votes.get(k, 0) < 0 else n for k in ARMS}
    p.update(N=n, U=c["forecast_pct"]["U"])
    return {
        "forecast_pct": p,
        "forecast_sign": {k: direction(v) for k, v in p.items()},
        "observed_pct": c["observed_pct"],
        "observed_sign": c["observed_sign"],
    }


def details(history: list[dict]) -> dict:
    usable = [c for c in history if c["signal"]["state"] == "usable"]
    return {
        "states": dict(Counter(c["signal"]["state"] for c in history)),
        "complete": sum(c["signal"]["complete"] for c in usable),
        "oracle": {
            sign: sum(
                c["forecast_sign"]["N"] == -sign and c["observed_sign"] == sign
                for c in usable
            )
            for sign in (-1, 1)
        },
        "effects": {
            k: [
                (
                    r["origin"],
                    int(r["observed_sign"] == r["forecast_sign"][k])
                    - int(r["observed_sign"] == r["forecast_sign"]["N"]),
                )
                for r in history
                if r["forecast_sign"][k] != r["forecast_sign"]["N"]
            ]
            for k in ARMS
        },
        "history": history,
    }


def overlap(rows: list[dict]) -> dict:
    groups = []
    last = -6
    for i, w in enumerate(rows):
        hits = {}
        for k, c in w["cities"].items():
            s, y = c["forecast_sign"], c["observed_sign"]
            if s["B"] != s["N"]:
                hits[k] = int(s["B"] == y) - int(s["N"] == y)
        if hits:
            if i - last >= 6:
                groups.append({"net": 0, "calls": {}})
            groups[-1]["net"] += sum(hits.values())
            groups[-1]["calls"][w["origin"]] = hits
            last = i
    gains = [r["net"] for r in groups]
    return {"episodes": groups, "drop_best": sum(gains) - max([0, *gains])}


def study(proxy: dict, prior: dict, stage: str, accounts: dict) -> dict:
    projected = {}
    local = {city: [] for city in accounts}
    for panel in proxy.values():
        for w in panel[stage]["windows"]:
            t, at = w["origin"], w["issued_on"]
            for k, c in w["cities"].items():
                data = signal(accounts[k], k, t, at) if k in accounts else None
                result = call(c, data)
                projected[t, k] = result
                if data:
                    local[k].append(
                        {**result, "origin": t, "issued_on": at, "signal": data}
                    )
    stats, checks = {}, {}
    for key in ("primary", "external", "joint"):
        ws = join(proxy, stage) if key == "joint" else proxy[key][stage]["windows"]
        rows = [
            {
                "origin": w["origin"],
                "cities": {k: projected[w["origin"], k] for k in w["cities"]},
            }
            for w in ws
        ]
        stats[key] = {}
        for period, group in (("all", rows), ("recent", rows[-70:])):
            g = summarize(group, PAIRS)
            if g["scores"]["N"] != prior["results"][key][period]["scores"]["N"]:
                raise ValueError("unmatched N")
            stats[key][period] = g
            checks[key + period] = advance_gate(g, "initial")
        if key == "joint":
            stats[key]["overlap"] = overlap(rows)
    joint = stats["joint"]["all"]
    checks["events"] = stats["joint"]["overlap"]["drop_best"] > 0
    checks["outside"] = joint["omit_year"]["2024"]["B-N"] > 0
    checks["controls"] = all(joint["pairs"][k]["net"] > 0 for k in ("B-R", "B-L"))
    checks["blocks"] = all(
        v["B-N"]["hit_delta_pp"][0] > 0 for v in joint["intervals"].values()
    )
    return {
        "results": stats,
        "local": {k: details(v) for k, v in local.items()},
        "checks": checks,
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / file, h)
    for file, h in doc["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)

    def read(path) -> dict:
        return json.loads(_verified(path, doc["inputs"][path.name]))

    proxy = read(BASE)["publication_proxy"]
    inputs = {**read(BALANCES)["sources"], "深圳": read(SZ)["sources"]}
    accounts = {k: {r["observation_month"]: r for r in v} for k, v in inputs.items()}
    results = {
        s: study(proxy, v, s, accounts) for s, v in doc["publication_proxy"].items()
    }
    path = "scripts/analysis/run_city_credit_season_cross.py"
    return {
        **doc,
        "kind": "city_credit_season_cross_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**doc["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **doc["code_sha256"],
            path: sha256((ROOT / path).read_bytes()).hexdigest(),
        },
        "publication_proxy": results,
        "passed": all(all(v["checks"].values()) for v in results.values()),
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
