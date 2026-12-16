"""Evaluate the breadth of Wuhan new-home demand on resale turns, without extrapolating."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import compare, forecast, gates
from .city_paired_study import summarize
from .city_rise_diagnostics import joint_summary
from .city_rolling import EPSILON_PP
from .city_turn_gate import score
from .city_wuhan_district_source import MANIFEST, PROTOCOL, PROTOCOL_SHA
from .run_city_newhome_flow import LEDGER, LEDGER_SHA
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack

SOURCE = OUTPUT_ROOT / "city-wuhan-district-source-20261213-v1.json"
SOURCE_SHA = "804412c795f0f86c658d46a7aee71a8979284d7ba1e2acc948cad0c6185358dc"
CITY = "武汉"


def latest(t: date, at: str, reports: dict) -> dict:
    r = max((j for j, v in reports.items() if v["by"] < at), default=None)
    if r is None:
        return {"state": "unseen", "month": None}
    offset = (r.year - t.year) * 12 + r.month - t.month
    if offset >= 0:
        raise ValueError("future district bulletin")
    result = {"month": str(r)[:7]}
    if offset < -2:
        return {**result, "state": "stale"}
    months = [add_months(r, i) for i in range(-14, 1)]
    if not all(j in reports and reports[j]["by"] < at for j in months):
        return {**result, "state": "gap"}
    block = [reports[j] for j in months]
    subset = block[:3] + block[-3:]
    if not all(v["usable"] for v in subset):
        return {**result, "state": "disputed"}
    areas = block[-1]["values"].keys()
    if any(v["values"].keys() != areas for v in block):
        return {**result, "state": "boundary"}
    delta = {
        k: [
            sum(v["values"][k][j] for v in block[-3:])
            - sum(v["values"][k][j] for v in block[:3])
            for j in (0, 1)
        ]
        for k in areas
    }
    return {**result, "state": "complete", "delta": delta}


def decide(f: dict, last: int, signal: dict) -> dict:
    s = direction(f["B"])
    changes = list(signal.get("delta", {}).values())
    eligible = bool(changes and s and last * s <= 0)
    total = eligible and all(sum(col) * s < 0 for col in zip(*changes, strict=True))
    count = sum(a * s < 0 and b * s < 0 for a, b in changes)
    broad = eligible and 3 * count >= 2 * len(changes)
    return forecast(f, (total and broad, total, broad), district=signal, opposed=count)


def project(cal: Calendar, w: dict, reports: dict) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    if str(cal[m][0]) > w["issued_on"]:
        raise ValueError("late resale data")
    cells = {}
    for k, c in w["cities"].items():
        f = c["forecast_pct"]
        if k == CITY:
            signal = latest(date.fromisoformat(w["origin"]), w["issued_on"], reports)
            cells[k] = decide(f, direction(cal[m][1][k] - 100), signal)
        else:
            cells[k] = forecast(f, (False, False, False))
    return {**{k: w[k] for k in DATES}, "cities": cells}


def focus(ws: list[dict]) -> dict:
    rows = [{"origin": w["origin"], "cities": {CITY: w["cities"][CITY]}} for w in ws]
    counts: Counter[str] = Counter()
    before = complete = 0
    sides: Counter[str] = Counter()
    for w in ws:
        c = w["cities"][CITY]
        s = c["district"]
        counts[s["state"]] += 1
        ahead = bool(s["month"] and s["month"] > w["reference_month"])
        before += int(ahead)
        if s["state"] == "complete":
            complete += int(ahead)
        if c["forecast_sign"]["X"] * c["observed_sign"] < 0:
            sides[f"{c['forecast_sign']['X']}:{s['state']}"] += 1
    pairs = ("B-X", "M-X", "N-X", "B-M", "B-N")
    return {
        "all": summarize(rows, pairs),
        "recent": summarize(rows[-70:], pairs),
        "status": dict(counts),
        "newer": before,
        "complete_newer": complete,
        "misses": dict(sides),
    }


def local_gates(stages: dict) -> dict:
    out = {}
    for stage, d in stages.items():
        for period in ("all", "recent"):
            g = d[period]
            b, x = g["scores"]["B"], g["scores"]["X"]
            out[f"wuhan_{stage}_{period}"] = (
                b["hits"] >= x["hits"] + int(stage == "initial")
                and b["directional_n"] >= x["directional_n"]
                and b["balanced"] >= x["balanced"]
                and b["mae_pp"] <= x["mae_pp"] + EPSILON_PP
                and all(g["by_truth"][s]["B-X"]["net"] >= 0 for s in ("-1", "1"))
                and (
                    stage != "initial"
                    or all(g["pairs"][k]["net"] >= 0 for k in ("B-M", "B-N"))
                )
            )
    g = stages["initial"]["all"]
    out["wuhan_years"] = all(v["B-X"] > 0 for v in g["omit_year"].values())
    out["wuhan_blocks"] = all(
        v["B-X"]["hit_delta_pp"][0] > 0 for v in g["intervals"].values()
    )
    return out


def base() -> tuple[dict, dict, dict, dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    _verified(MANIFEST, source["manifest_sha256"])
    meta, _, prices, _ = inputs()
    if source["protocol_sha256"] != PROTOCOL_SHA or any(
        meta[k] != parent[k] for k in ("first_retrieval", "retrieval", "source_sha256")
    ):
        raise ValueError("changed clock or protocol")
    code = {}
    artifacts = {}
    for doc in (parent, source):
        for path, h in doc["code_sha256"].items():
            _verified(ROOT / path, h)
            code[path] = h
        for path, h in doc["inputs"].items():
            _verified(OUTPUT_ROOT / path, h)
            artifacts[path] = h
    for name in (
        "city_dual_study",
        "run_city_newhome_flow",
        "run_city_wuhan_demand",
        "run_city_wuhan_district",
    ):
        path = f"scripts/analysis/{name}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    meta.update(
        inputs={**artifacts, LEDGER.name: LEDGER_SHA, SOURCE.name: SOURCE_SHA},
        code_sha256=code,
        district_available_at=source["input_available_at"],
        protocol_sha256=PROTOCOL_SHA,
    )
    return (
        meta,
        prices,
        parent["publication_proxy"],
        {date.fromisoformat(r["month"] + "-01"): r for r in source["sources"]},
    )


def build() -> dict:
    meta, prices, prior, reports = base()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    local = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            if any(w["issued_on"] >= meta["district_available_at"][:10] for w in ws):
                raise ValueError("review retrieval clock")
            calls = [project(prices[name], w, reports) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            result = pack(rows, p[stage])
            for period in ("all", "recent"):
                if result[period]["scores"]["X"] != p[stage][period]["scores"]["B"]:
                    raise ValueError("changed peer benchmark")
            result["vs_peer"] = compare(rows)
            proxy[name][stage] = result
        joint[stage] = joint_summary(proxy, stage)
        local[stage] = focus(proxy["primary"][stage]["windows"])
    results = {**gates(proxy, joint), **local_gates(local)}
    return {
        **meta,
        "kind": "wuhan_district_v1",
        "publication_proxy": proxy,
        "joint": joint,
        "wuhan": local,
        "checks": results,
        "passed": all(results.values()),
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
