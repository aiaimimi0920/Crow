"""Evaluate the response of realty shares to each observable long-rate cut."""

from __future__ import annotations

import argparse
import json
from bisect import bisect_left
from datetime import date, timedelta
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_equity_source import Quotes, load, relative
from .city_financing import Rates, policy, rate_calendar
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_equity import BUNDLE
from .run_city_financing import RATES, RATES_SHA
from .run_city_path_match import checks
from .run_city_pulse import OMIT
from .run_city_range import diagnostics
from .run_city_range_equity import absolute
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CUT_RESPONSE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ebe1d3c330447b63e073076d3efc85737096f2449c13c98601615d86b5c023ef"
LEDGER = OUTPUT_ROOT / "city-pulse-20261213-v1.json"
LEDGER_SHA = "d807b210454fadf50a077c0ca6828e1a7e9cbbf30c364f48348871f19a31030f"


def response(quotes: Quotes, event: date, at: date) -> dict | None:
    if event >= at or at > quotes.dates[-1]:
        raise ValueError("invalid event clock")
    i, j = (bisect_left(quotes.dates, day) for day in (event, at))
    if not i or j == i:
        return None
    a, b = quotes.dates[i - 1], quotes.dates[j - 1]
    sides = {
        ((y[0] > x[0]) - (y[0] < x[0]), relative(x, y))
        for x in (quotes.daily[a], quotes.monthly.get(a, quotes.daily[a]))
        for y in (quotes.daily[b], quotes.monthly.get(b, quotes.daily[b]))
    }
    if len(sides) != 1:
        raise ValueError("ambiguous event response")
    ((realty, side),) = sides
    return {"start": str(a), "stop": str(b), "realty": realty, "side": side}


def decide(c: dict, cut: bool, event: dict | None, quarter: dict | None) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UFAQ"}
    q = pct["Q"]
    local = c["speed"] == 1
    rising = bool(event and event["realty"] == 1)
    ahead = bool(rising and event and event["side"] == 1)
    flags = {
        "B": local and ahead,
        "T": local and rising,
        "S": ahead,
        "M": local and quarter and quarter["realty"] == quarter["side"] == 1,
        "N": local,
    }
    pct.update({k: -q / 2 if cut and q < 0 and v else q for k, v in flags.items()})
    return {
        "speed": c["speed"],
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(w: dict, rates: Rates, quotes: Quotes) -> dict:
    at = date.fromisoformat(w["issued_on"])
    rate = policy(rates, at - timedelta(days=1))
    event = quarter = None
    if rate["cut"]:
        event = response(quotes, date.fromisoformat(rate["event"]), at)
        quarter = absolute(quotes, at)
    return {
        **{k: w[k] for k in DATES},
        "rate": rate,
        "event_return": event,
        "quarter": quarter,
        "cities": {
            k: decide(c, rate["cut"], event, quarter) for k, c in w["cities"].items()
        },
    }


def audit(rows: list[dict]) -> dict:
    diag = diagnostics(rows)
    diag["not_ahead"] = diag.pop("protected")
    groups: dict[str, list] = {
        k: []
        for k in (
            "benchmark",
            "lpr",
            "outside_three",
            "without_beijing",
            "down",
            "cut",
            "covered",
            "rising",
            "ahead",
            "local",
        )
    }
    events: dict[str, list] = {}
    first: dict[str, str] = {}
    for w in rows:
        day, rate = w["origin"], w["rate"]
        event = w["event_return"]
        if rate["cut"]:
            events.setdefault(rate["event"], [])
        for city, c in w["cities"].items():
            f = c["forecast_sign"]
            groups[rate["series"]].append(c)
            if day[:4] not in OMIT:
                groups["outside_three"].append(c)
            if city != "北京":
                groups["without_beijing"].append(c)
            if f["Q"] >= 0:
                continue
            groups["down"].append(c)
            if not rate["cut"]:
                continue
            events[rate["event"]].append(c)
            if f["B"] > 0:
                first.setdefault(rate["event"], w["issued_on"])
            for k, use in (
                ("cut", True),
                ("covered", event is not None),
                ("rising", event and event["realty"] == 1),
                ("ahead", f["S"] > 0),
                ("local", f["B"] > 0),
            ):
                if use:
                    groups[k].append(c)
    for k, cs in groups.items():
        diag[k] = {
            **paired(cs, "B", "Q"),
            "actual_up": sum(c["observed_sign"] > 0 for c in cs),
        }
    diag["events"] = {
        k: {**paired(cs, "B", "Q"), "first": first.get(k)} for k, cs in events.items()
    }
    return diag


def evaluate(cal: Calendar, prior: dict, rates: Rates, quotes: Quotes) -> dict:
    windows = prior["windows"]
    calls = [project(w, rates, quotes) for w in windows]
    rows = [score(cal, c, w) for c, w in zip(calls, windows, strict=True)]
    out: dict = {"windows": rows, "diagnostics": audit(rows)}
    for key, group in (("all", rows), ("recent", rows[-70:]), ("matched", rows[-156:])):
        if key not in prior:
            continue
        stats = summarize(group, PAIRS)
        if any(stats["scores"][k] != prior[key]["scores"][k] for k in "UFAQ"):
            raise ValueError("changed reference scores")
        out[key] = stats
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _, _ = load_inputs()
    code = old["code_sha256"].copy()
    for path, digest in code.items():
        _verified(ROOT / path, digest)
    for path, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    for module in (
        "run_city_cut_response",
        "run_city_range_equity",
        "city_financing",
        "run_city_financing",
    ):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    quotes, _ = load(BUNDLE)
    inputs = json.loads(_verified(RATES, RATES_SHA))["sources"]
    at = date(2026, 12, 13)
    rates = rate_calendar(inputs, "publication_proxy", at)
    actual = rate_calendar(inputs, "retrieval", at)
    first = min(d for group in actual.values() for _, d, _ in group)
    if (
        str(quotes.taken) != old["first_retrieval"]["equity_bundle"]
        or old["retrieval"] != meta["retrieval"]
        or first <= date(2026, 4, 30)
    ):
        raise ValueError("changed actual availability")
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {s: evaluate(prices[name], p, rates, quotes) for s, p in stages.items()}
        d = panel["initial"]["diagnostics"]
        net = panel["initial"]["all"]["pairs"]["B-Q"]["net"]
        gates[name] = {
            **checks(panel),
            **{
                k: d[k]["net"] > 0
                for k in (
                    "benchmark",
                    "lpr",
                    "outside_years",
                    "outside_three",
                    "without_beijing",
                )
            },
            "up_2014": d["up_2014"]["net"] >= 0,
            "turns": d["turn_up"]["net"] + d["turn_down"]["net"] > 0,
            "omit_cut": bool(d["events"])
            and all(net > v["net"] for v in d["events"].values()),
        }
        proxy[name] = panel
    return {
        **old,
        "code_sha256": code,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA, RATES.name: RATES_SHA},
        "first_retrieval": {**old["first_retrieval"], "rates": str(first)},
        "kind": "resale_cut_response_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in PRIMARY),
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
