"""Do simultaneous improvements within the same size segment predict local rebounds?"""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_direction import direction
from .city_paired_bands import ORDERS, calendar, forecast
from .city_paired_bands_source import PROTOCOL, PROTOCOL_SHA
from .city_reversal_metrics import paired
from .run_city_down_scale import joint
from .run_city_equity_delay import PARENT, PARENT_SHA
from .run_city_regime import _verified
from .run_city_registered_gz import PRICE, summary
from .run_city_revision_consensus import stability
from .run_city_revision_exit import acceptable

SOURCE = OUTPUT_ROOT / "city-paired-bands-source-20261213-v1.json"
SOURCE_SHA = "e66b44c85148eca19adfe1f3dbc308b0d750f5a5cb6d6004e30709688405aaff"
DELAY = OUTPUT_ROOT / "city-equity-delay-20261213-v1.json"
DELAY_SHA = "4c918dbbf926cf316d905805aee311c7bbda83ac65c06f4c804c84f09980f8c1"


def keep(n: float) -> dict:
    return {
        "forecast_pct": dict.fromkeys((*"INBMAWH", *ORDERS), n),
        "forecast_sign": dict.fromkeys((*"INBMAWH", *ORDERS), direction(n)),
        "flip": False,
        "roll": False,
        "complete": False,
        "eligible": False,
    }


def replay(price: dict, cal: dict, stage: str) -> dict:
    panels = {k: p["windows"] for k, p in price["publication_proxy"].items()}
    groups = price["groups"]
    for batch in zip(*(ws[-156:] for ws in panels.values()), strict=True):
        if len({(w["origin"], w["issued_on"], w["label_ready"]) for w in batch}) != 1:
            raise ValueError("asynchronous donor information")
    forecasts = {w["origin"]: forecast(w, cal, stage) for w in joint(panels, groups)}
    result = {}
    for group, ws in panels.items():
        rows = []
        for w in ws:
            t = w["origin"]
            if t not in forecasts and (group != "primary" or t >= "2013-05"):
                raise ValueError("missing common month")
            cells = {}
            for k, c in w["cities"].items():
                n = c["forecast_pct"]["I" if stage == "initial" else "N"]
                call = forecasts[t][k] if t in forecasts else keep(n)
                if call["forecast_pct"]["N"] != n or groups[k] != group:
                    raise ValueError("mismatched city benchmark")
                cells[k] = {
                    **call,
                    "observed_pct": c["observed_pct"],
                    "observed_sign": c["observed_sign"],
                }
            rows.append(
                {
                    "origin": t,
                    "issued_on": t if stage == "initial" else w["issued_on"],
                    "cities": cells,
                }
            )
        result[group] = rows
    result["joint"] = joint(result, groups)
    return result


def details(ws: list[dict]) -> dict:
    cs = [c for w in ws for c in w["cities"].values() if c["eligible"]]
    valid = [c for c in cs if c["complete"]]
    return {
        "eligible": len(cs),
        "missed": sum(c["observed_sign"] == 1 for c in cs),
        "valid": len(valid),
        "valid_missed": sum(c["observed_sign"] == 1 for c in valid),
        "only_paired": paired(
            [c for c in valid if c["flip"] and not c["roll"]], "B", "N"
        ),
        "only_aggregate": paired(
            [c for c in valid if c["roll"] and not c["flip"]], "M", "N"
        ),
        "both": paired([c for c in valid if c["roll"] and c["flip"]], "B", "N"),
        "permutations": {p: paired(valid, p, "N") for p in ORDERS},
    }


def study(price: dict, cal: dict, stage: str, ref: dict) -> dict:
    panels = replay(price, cal, stage)
    common = panels["joint"]
    reports = {k: summary(ws) for k, ws in panels.items()}
    for k, report in reports.items():
        for period, row in report.items():
            row["aggregate_changes"] = row.pop("exit_count")
            if row["scores"]["N"] != ref["reports"][k][period]["scores"]["N"]:
                raise ValueError("changed reference scores")
        for period, prefix in (("all", ""), ("census", "2021-10")):
            report[period]["diagnostics"] = details(
                [w for w in panels[k] if w["origin"] >= prefix]
            )
    out = {
        "reports": reports,
        "stability": {k: stability(common, k) for k in "BMAW"},
        "actions": [
            {"origin": w["origin"], "city": k, **c}
            for w in common
            for k, c in w["cities"].items()
            if "evidence" in c
        ],
    }
    checks = criteria(out)
    return {**out, "checks": checks, "passed": all(checks.values())}


def criteria(out: dict) -> dict:
    checks = {}
    for k in ("primary", "external", "joint"):
        for s in ("all", "recent", "census", "weak_years"):
            checks[k + "_" + s] = acceptable(
                out["reports"][k][s], s in ("all", "census")
            )
    g = out["reports"]["joint"]["all"]
    b = out["stability"]["B"]
    checks["events"] = min(b["drop_two"], b["drop_year_window"], b["first"]["net"]) > 0
    checks["blocks"] = all(
        iv["B"]["hit_delta_pp"][0] > 0 for iv in g["intervals"].values()
    )
    x, y = g["scores"]["B"], g["scores"]["M"]
    checks["control"] = x["hits"] > y["hits"] and x["mae_pp"] <= y["mae_pp"]
    permutations = g["diagnostics"]["permutations"]
    checks["matched"] = all(
        permutations["012"]["net"] > permutations[p]["net"] for p in ORDERS[1:]
    )
    return checks


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(PARENT, PARENT_SHA))
    delay = json.loads(_verified(DELAY, DELAY_SHA))
    src = json.loads(_verified(SOURCE, SOURCE_SHA))
    if (
        delay["parent_sha256"] != PARENT_SHA
        or src["protocol_sha256"] != PROTOCOL_SHA
        or any(parent["inputs"][k] != v for k, v in src["inputs"].items())
    ):
        raise ValueError("wrong source lineage")
    code = {**parent["code_sha256"], **delay["code_sha256"], **src["code_sha256"]}
    for file, h in {**code, **parent["sources"]}.items():
        _verified(ROOT / file, h)
    for file, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / file, h)
    for file in (
        "scripts/analysis/run_city_paired_bands.py",
        "scripts/analysis/city_paired_bands.py",
    ):
        code[file] = sha256((ROOT / file).read_bytes()).hexdigest()
    price = json.loads(_verified(OUTPUT_ROOT / PRICE, parent["inputs"][PRICE]))
    cal = calendar(parent["inputs"], src)
    results = {s: study(price, cal, s, parent[s]) for s in ("initial", "revision")}
    return {
        "kind": "city_paired_bands_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **parent["inputs"],
            PARENT.name: PARENT_SHA,
            DELAY.name: DELAY_SHA,
            SOURCE.name: SOURCE_SHA,
        },
        "code_sha256": code,
        "sources": parent["sources"],
        "groups": price["groups"],
        "seed": parent["seed"],
        "draws": parent["draws"],
        "sensitivity_only": parent["sensitivity_only"],
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "input_available_at": src["input_available_at"],
        "extra": parent["extra"],
        **results,
        "passed": all(x["passed"] for x in results.values())
        and all(acceptable(x, False) for x in parent["extra"].values()),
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
