"""Test synchronous turns outside the six cities supplying turnover evidence."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_weekly_turnover import CITIES
from .run_city_regime import _verified
from .run_city_volume_chain import TABLE, TABLE_SHA
from .run_city_weekly_turnover import DOCS, SOURCE, SOURCE_SHA, focus

PROTOCOL = DOCS / "CITY_VOLUME_SPILLOVER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "28c5e1e1c391fa49273a4a52b556643ed451a8dc86cc2a3c3b36838b74c0998a"
PRIOR = OUTPUT_ROOT / "city-volume-chain-20261213-v1.json"
PRIOR_SHA = "fe8b8e52d5fbdd0308be849f3190416ee2bb824d0732b377b3e74507d75db3f5"
PAIRS = tuple("B-" + k for k in "UQTDMNXY") + tuple(k + "-D" for k in "MNXY")


def consensus(signals: dict, need: int = 2, omit: str = "") -> int:
    votes = [v for city, v in signals.items() if city != omit]
    return votes[0] if len(votes) >= need and len(set(votes)) == 1 else 0


def signals(row: dict) -> dict:
    def changed(key: str) -> dict:
        votes = {}
        for city in CITIES:
            f = row["cities"][city]["forecast_sign"]
            if f[key] * f["D"] < 0:
                votes[city] = f[key]
        return votes

    z, chain = changed("Z"), changed("B")
    b, m = consensus(z), consensus(chain)
    return {
        "Z": z,
        "chain": chain,
        "B": b,
        "M": m,
        "N": consensus(z, 1),
        "X": b,
        "Y": b if b == m else 0,
        "omit": {k: consensus(z, omit=k) for k in CITIES},
    }


def decide(f: dict, votes: dict, ticks: list[int]) -> dict:
    pct = {k: f[k] for k in "UQTD"}
    d = pct["D"]
    local = (
        bool(ticks)
        and (prod(ticks[-3:]) - 1000**3) * d > 0
        and (prod(ticks[6:]) - prod(ticks[:6])) * d > 0
    )
    for k in "BMNXY":
        pct[k] = -d / 2 if ticks and (k == "X" or local) and votes[k] * d < 0 else d
    return {
        "local": local,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, w: dict, alerts: dict) -> dict:
    v = alerts.get(w["issued_on"], {})
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [add_months(m, i) for i in range(-11, 1)]
    cells = {}
    for city, c in w["cities"].items():
        ticks = []
        if v and city not in CITIES:
            if any(str(cal[i][0]) > w["issued_on"] for i in months):
                raise ValueError("unavailable price input")
            values = [cal[i][1][city] * 10 for i in months]
            if any(x != round(x) or x <= 0 for x in values):
                raise ValueError("invalid index")
            ticks = [round(x) for x in values]
        cells[city] = decide(c["forecast_pct"], v, ticks)
    return {**{k: w[k] for k in DATES}, "cities": cells}


def targets(proxy: dict, stage: str) -> dict:
    panels: dict = {k: [] for k in ("primary", "external", "rest", "all")}
    for group in zip(
        *(p[stage]["windows"][-52:-4] for p in proxy.values()), strict=True
    ):
        row = group[0]
        if any(any(w[k] != row[k] for k in DATES) for w in group):
            raise ValueError("unaligned targets")
        buckets: dict[str, dict] = {k: {} for k in panels}
        for name, w in zip(proxy, group, strict=True):
            for city, c in w["cities"].items():
                if city in CITIES:
                    if c["forecast_pct"]["B"] != c["forecast_pct"]["D"]:
                        raise ValueError("changed donor forecast")
                    continue
                buckets[name if name in PRIMARY else "rest"][city] = c
                buckets["all"][city] = c
        if [len(cs) for cs in buckets.values()] != [3, 8, 35, 46]:
            raise ValueError("wrong transfer population")
        for key, cs in buckets.items():
            panels[key].append({**row, "cities": cs})
    return panels


def evaluate(rows: list[dict], alerts: dict) -> dict:
    omit = dict.fromkeys(CITIES, 0)
    events = []
    phases: list[list] = [[] for _ in range(6)]
    for w in rows:
        v = alerts[w["issued_on"]]
        cs = list(w["cities"].values())
        phases[(int(w["origin"][5:7]) - 1) % 6].extend(cs)
        for c in cs:
            if c["local"]:
                d = c["forecast_sign"]["D"]
                for k, side in v["omit"].items():
                    if side * d < 0:
                        omit[k] += int(c["observed_sign"] == side) - int(
                            c["observed_sign"] == d
                        )
        if v["M"] or v["N"] or v["B"]:
            events.append(
                {
                    "origin": w["origin"],
                    "up": sum(c["observed_sign"] > 0 for c in cs),
                    "comparison": paired(cs, "B", "D"),
                    **v,
                }
            )
    return {
        **summarize(rows, PAIRS),
        "events": events,
        "omit_donor": omit,
        "phases": [paired(cs, "B", "D") for cs in phases],
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    _verified(SOURCE, SOURCE_SHA)
    _verified(TABLE, TABLE_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in old["code_sha256"].items():
        _verified(ROOT / k, h)
    for k, h in old["inputs"].items():
        _verified(OUTPUT_ROOT / k, h)
    meta, _, prices, _, _ = load_inputs()
    history = old["publication_proxy"]
    if old["retrieval"] != meta["retrieval"]:
        raise ValueError("changed actual clock")
    proxy: dict = {name: {} for name in history}
    groups = {}
    gates = {}
    for stage in ("initial", "revision"):
        alerts = {w["issued_on"]: signals(w) for w in focus(history, stage)}
        for name, p in history.items():
            b = p[stage]
            ws = b["windows"]
            calls = [project(prices[name], w, alerts) for w in ws]
            rows = [
                score(prices[name], call, w) for call, w in zip(calls, ws, strict=True)
            ]
            result: dict = {"windows": rows}
            for period, subset in (("all", rows), ("recent", rows[-70:])):
                g = summarize(subset, PAIRS)
                if any(g["scores"][k] != b[period]["scores"][k] for k in "UQTD"):
                    raise ValueError("changed prior forecasts")
                result[period] = g
                if name in PRIMARY:
                    gates[f"{name}_{stage}_{period}"] = g["pairs"]["B-D"]["net"] >= int(
                        stage == "initial"
                    )
            proxy[name][stage] = result
        groups[stage] = {
            k: evaluate(ws, alerts) for k, ws in targets(proxy, stage).items()
        }
        g = groups[stage]["all"]
        gates[stage] = (
            g["pairs"]["B-D"]["net"] > 0
            and g["pairs"]["B-D"]["mae_delta_pp"] <= EPSILON_PP
            and all(g["by_truth"][s]["B-D"]["net"] >= 0 for s in ("-1", "1"))
            and all(g["pairs"]["B-" + k]["net"] >= 0 for k in "MNXY")
        )
    g = groups["initial"]["all"]
    gates.update(
        omit_year=all(v["B-D"] > 0 for v in g["omit_year"].values()),
        blocks=all(v["B-D"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()),
        omit_donor=min(g["omit_donor"].values()) > 0,
    )
    return {
        **meta,
        "kind": "resale_volume_spillover_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": {
            **old["code_sha256"],
            "scripts/analysis/run_city_volume_spillover.py": sha256(
                Path(__file__).read_bytes()
            ).hexdigest(),
        },
        "inputs": {**old["inputs"], PRIOR.name: PRIOR_SHA},
        "first_retrieval": old["first_retrieval"],
        "publication_proxy": proxy,
        "targets": groups,
        "checks": gates,
        "passed": all(gates.values()),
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
