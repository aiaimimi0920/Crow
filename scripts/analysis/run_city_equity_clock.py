"""Move only the paired absolute equity vote to an earlier observed close."""

from __future__ import annotations

import argparse
import json
from bisect import bisect_left
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_direction import direction
from .city_equity_source import Quotes, load
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_equity import BUNDLE
from .run_city_range_equity import absolute
from .run_city_regime import _verified
from .run_city_registered_gz import summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable
from .run_city_same_quote import PACE
from .run_city_same_quote import PARENT as TIDE

PARENT = OUTPUT_ROOT / "city-same-quote-20261213-v1.json"
PARENT_SHA = "bcd1330b33ad978b4aecd2b0bbb3a5c450801e08d92ada65e56db125e2c650f5"
PROTOCOL = ROOT / "docs/analysis/six-month/CITY_EQUITY_CLOCK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "05b78568fcc7aec9ff4084845c8e71640c95a6cdd2c41f067a846a5170a90212"
RANGE = "city-range-equity-20261213-v1.json"
DUAL = "city-sustained-turn-20261213-v1.json"


def clocks(quotes: Quotes, schedule: dict) -> dict:
    out = {}
    previous = None
    for pair in zip(
        schedule["initial"]["windows"], schedule["revision"]["windows"], strict=True
    ):
        t = date.fromisoformat(pair[0]["origin"])
        if t.day != 12 or (previous and add_months(previous, 1) != t):
            raise ValueError("nonconsecutive issue schedule")
        previous = t
        for i, w in enumerate(pair):
            day = date.fromisoformat(w["issued_on"])
            if not (
                w["origin"] == str(t)
                and (day == t if i == 0 else t < day < add_months(t, 1).replace(day=1))
            ):
                raise ValueError("invalid issue day")
            j = bisect_left(quotes.dates, day)
            prior = next(reversed(out)) if out else None
            out[str(day)] = {
                "current": absolute(quotes, day),
                "previous_issue": prior,
                "previous": out[prior]["current"] if prior else None,
                "week": absolute(quotes, quotes.dates[j - 5]) if j >= 69 else None,
            }
    return out


def decide(path: dict, stock: dict, market: dict, times: dict, model: str) -> dict:
    q = path["Q"]
    n = path[model]
    if not (
        q == market["Q"] == stock["Q"]
        and stock["B"] == market["S"]
        and path["T"] == market["T"]
    ):
        raise ValueError("different upstream signals")
    layers = "TDZXNB" if model == "B" else "TDZX"
    eligible = bool(
        direction(q)
        and stock["T"] != q
        and market["L"] == q
        and all(path[k] == stock["B"] for k in layers)
    )

    def vote(info: dict | None) -> float:
        if not eligible or not info:
            return n
        return q if info["realty"] == info["broad"] == direction(q) else -q / 2

    if vote(times["current"]) != n:
        raise ValueError("stock branch not reproduced")
    b = vote(times["previous"])
    m = vote(times["week"])
    pct = {
        "N": n,
        "I": q,
        "B": b,
        "M": m,
        "A": b if b == q else n,
        "W": b if b == m else n,
        "H": n / 2 if b != n else n,
    }
    return {
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
        "flip": b != n,
        "roll": m != n,
        "eligible": eligible,
    }


def replay(streams: list[list[dict]], calendar: dict, model: str) -> list[dict]:
    result = []
    for w, s, m in zip(*streams, strict=True):
        at = w["issued_on"]
        clock = calendar[at]
        if s["equity"] != clock["current"] or any(
            any(
                other[k] != w[k]
                for k in (
                    "origin",
                    "issued_on",
                    "reference_month",
                    "target_month",
                    "label_ready",
                )
            )
            or other["cities"].keys() != w["cities"].keys()
            for other in (s, m)
        ):
            raise ValueError("unmatched dates or equity prices")
        cells = {}
        for k, c in w["cities"].items():
            prediction = decide(
                c["forecast_pct"],
                s["cities"][k]["forecast_pct"],
                m["cities"][k]["forecast_pct"],
                clock,
                model,
            )
            cells[k] = {
                **prediction,
                "observed_pct": c["observed_pct"],
                "observed_sign": c["observed_sign"],
            }
        result.append({"origin": w["origin"], "issued_on": at, "cities": cells})
    return result


def study(
    sources: list[dict], calendar: dict, groups: dict, stage: str, model: str
) -> dict:
    panels = {
        k: replay([p[k][stage]["windows"] for p in sources], calendar, model)
        for k in sources[0]
    }
    common = joint(panels, groups)
    reports = {k: summary(ws) for k, ws in {**panels, "joint": common}.items()}
    for parts in reports.values():
        for row in parts.values():
            row["five_day_changes"] = row.pop("exit_count")
    actions = [
        {"origin": w["origin"], "issued_on": w["issued_on"], "city": k, **c}
        for w in common
        for k, c in w["cities"].items()
        if c["flip"] or c["roll"]
    ]
    removed = {}
    for key, excluded in (("july", ("2015-07",)), ("both", ("2015", "2021"))):
        cs = [
            c
            for w in common
            if not w["origin"].startswith(excluded)
            for c in w["cities"].values()
        ]
        removed[key] = {k: paired(cs, k, "N") for k in "BMAW"}
    return {
        "reports": reports,
        "actions": actions,
        "without": removed,
        "eligible": sum(c["eligible"] for w in common for c in w["cities"].values()),
        "stability": {k: stability(common, k) for k in "BMAW"},
    }


def evaluate(main: dict, control: dict) -> dict:
    checks = {}
    for k in ("primary", "external", "joint"):
        for s in ("all", "recent", "census", "weak_years"):
            checks[k + "_" + s] = acceptable(
                main["reports"][k][s], s in ("all", "census")
            )
        checks[k + "_E"] = acceptable(control["reports"][k]["all"], False)
    g = main["reports"]["joint"]["all"]
    b = main["stability"]["B"]
    checks["events"] = min(b["drop_two"], b["drop_year_window"], b["first"]["net"]) > 0
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in g["intervals"].values()
    )
    x, y = g["scores"]["B"], g["scores"]["M"]
    checks["control"] = x["hits"] > y["hits"] and x["mae_pp"] <= y["mae_pp"]
    return checks


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    for file, h in {**parent["code_sha256"], **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    sources = [
        json.loads(_verified(OUTPUT_ROOT / name, parent["inputs"][name]))[
            "publication_proxy"
        ]
        for name in (PACE, RANGE, DUAL)
    ]
    quotes, _ = load(BUNDLE)
    calendar = clocks(quotes, sources[0]["primary"])
    results = {}
    changes = []
    for stage in ("initial", "revision"):
        main, control = [
            study(sources, calendar, parent["groups"], stage, k) for k in "BX"
        ]
        checks = evaluate(main, control)
        results[stage] = {
            **main,
            "control_E": control,
            "checks": checks,
            "passed": all(checks.values()),
        }
        changes.append({(a["origin"], a["city"]) for a in main["actions"] if a["flip"]})
    tide = json.loads(_verified(TIDE, parent["inputs"][TIDE.name]))
    extra = {stage: tide[stage]["extra"]["full"] for stage in results}
    if any(
        v["n"] != 589 or v["flip_count"] or v["scores"]["N"] != v["scores"]["B"]
        for v in extra.values()
    ):
        raise ValueError("unexpected changes in early local-only control")
    file = "scripts/analysis/run_city_equity_clock.py"
    return {
        **{
            k: v
            for k, v in parent.items()
            if k not in ("initial", "control_E", "checks")
        },
        "kind": "city_equity_clock_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**parent["inputs"], PARENT.name: PARENT_SHA},
        "code_sha256": {
            **parent["code_sha256"],
            file: sha256((ROOT / file).read_bytes()).hexdigest(),
        },
        "calendar": calendar,
        "equity_retrieved": str(quotes.taken),
        "extra": extra,
        **results,
        "overlap": sorted(changes[0] & changes[1]),
        "passed": all(v["passed"] for v in results.values())
        and all(acceptable(x, False) for x in extra.values()),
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
