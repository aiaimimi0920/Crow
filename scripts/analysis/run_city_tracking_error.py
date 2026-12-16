"""Use six completed, disjoint half-years to gauge dependence on the market."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import BASKET
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY, load_inputs
from .city_paired_study import summarize
from .city_rebound import PAIRS
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_breakaway import LEDGER, LEDGER_SHA, tick
from .run_city_path_match import checks
from .run_city_pulse import OMIT
from .run_city_range import diagnostics
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_TRACKING_ERROR_PROTOCOL_20261213.md"
PROTOCOL_SHA = "31a009bdd0d3360836da68798d04f08888bbceeccbf41760b97975c042280b53"
MARKET = "city-scenario-shift-20261213-v1.json"


def tracking(local: list[int], market2: list[int]) -> dict:
    if len(local) != 6 or len(market2) != 6:
        raise ValueError("six disjoint half-years required")
    pairs = list(zip(local, market2, strict=True))
    return {
        "distance2": sum(abs(2 * x - y) for x, y in pairs),
        "market2": sum(map(abs, market2)),
        "local2": 2 * sum(map(abs, local)),
        "together": sum(x * y > 0 for x, y in pairs),
    }


def history(
    cal: Calendar, ref: Calendar, m: date, at: date, cities: tuple[str, ...]
) -> dict:
    months = [add_months(m, i) for i in range(-36, 0)]
    if months[0] < max(min(cal), min(ref)):
        return {}
    for i in months:
        if (
            max(cal[i][0], ref[i][0]) >= at
            or cal[i][1].keys() != set(cities)
            or ref[i][1].keys() != set(BASKET)
        ):
            raise ValueError("late or incomplete tracking history")

    def change(prices: Calendar, city: str, span: list[date]) -> int:
        return prod(1000 + tick(prices[i][1][city]) for i in span) - 1000**6

    market = []
    spans = [months[i : i + 6] for i in range(0, 36, 6)]
    for span in spans:
        values = sorted(change(ref, k, span) for k in BASKET)
        market.append(values[7] + values[8])
    return {
        k: tracking([change(cal, k, span) for span in spans], market) for k in cities
    }


def decide(old: dict, r: int, h: dict) -> dict:
    pct = {k: old[k] for k in "UFAQ"}
    q = pct["Q"]
    flags = dict.fromkeys("BTSMN", False)
    if r * direction(q) < 0 and h:
        tight = h["distance2"] < h["market2"]
        same = h["together"] > 3
        flags = {
            "B": tight,
            "T": True,
            "S": h["distance2"] < h["local2"],
            "M": same,
            "N": tight and same,
        }
    pct.update({k: -q / 2 if v else q for k, v in flags.items()})
    return {
        "tracking": h,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(cal: Calendar, ref: Calendar, w: dict, market: dict) -> dict:
    if any(w[k] != market[k] for k in DATES) or market["R"] not in (-1, 0, 1):
        raise ValueError("misaligned market call")
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    r = market["R"]
    stats = history(cal, ref, m, at, tuple(w["cities"])) if r else {}
    return {
        **{k: w[k] for k in DATES},
        "R": r,
        "cities": {
            k: decide(c["forecast_pct"], r, stats.get(k, {}))
            for k, c in w["cities"].items()
        },
    }


def audit(rows: list[dict]) -> dict:
    diag = diagnostics(rows)
    diag["blocked_gain"] = diag.pop("protected")
    groups: dict[str, list] = {"outside_three": [], "without_beijing": []}
    for w in rows:
        for k, c in w["cities"].items():
            if k != "北京":
                groups["without_beijing"].append(c)
            if w["origin"][:4] not in OMIT:
                groups["outside_three"].append(c)
            f = c["forecast_sign"]
            if f["Q"] == f["T"]:
                continue
            result = "right" if w["R"] == w["market_truth"] else "wrong"
            branch = "blocked" if f["B"] == f["Q"] else "allowed"
            for key in (branch, branch + "_" + result, branch + "_" + k):
                groups.setdefault(key, []).append(c)
    diag["opportunities"] = {
        k: paired(cs, "T", "Q")
        for k, cs in groups.items()
        if k.startswith(("blocked", "allowed"))
    }
    for k in ("outside_three", "without_beijing"):
        diag[k] = paired(groups[k], "B", "Q")
    return diag


def evaluate(
    cal: Calendar, ref: Calendar, prior: dict, market: dict, control: dict | None
) -> dict:
    windows = prior["windows"]
    calls = [project(cal, ref, w, market[w["origin"]]) for w in windows]
    rows = []
    for i, (c, w) in enumerate(zip(calls, windows, strict=True)):
        if control is not None:
            base = control["windows"][i]
            if any(w[k] != base[k] for k in DATES) or any(
                v["forecast_pct"]["T"] != base["cities"][k]["forecast_pct"]["T"]
                for k, v in c["cities"].items()
            ):
                raise ValueError("changed direct market control")
        row = score(cal, c, w)
        row["market_truth"] = market[w["origin"]]["market_truth"]
        rows.append(row)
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
    meta, ref, prices, _, _ = load_inputs()
    for path, digest in old["code_sha256"].items():
        _verified(ROOT / path, digest)
    for path, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    if old["retrieval"] != meta["retrieval"]:
        raise ValueError("changed retrieval clock")
    base = json.loads(_verified(OUTPUT_ROOT / MARKET, old["inputs"][MARKET]))[
        "publication_proxy"
    ]
    signals = {
        stage: {w["origin"]: w for w in batch["windows"]}
        for stage, batch in base["primary"].items()
    }
    code = old["code_sha256"].copy()
    for module in ("run_city_breakaway", "run_city_tracking_error"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = {}
    gates = {}
    for name, stages in old["publication_proxy"].items():
        panel = {
            s: evaluate(
                prices[name],
                ref,
                p,
                signals[s],
                None if name == "wide" else base[name][s],
            )
            for s, p in stages.items()
        }
        d = panel["initial"]["diagnostics"]
        gates[name] = {
            **checks(panel),
            **{
                k: d[k]["net"] > 0
                for k in ("outside_years", "outside_three", "without_beijing")
            },
            "turns": d["turn_up"]["net"] + d["turn_down"]["net"] > 0,
            "up_2014": d["up_2014"]["net"] >= 0,
        }
        proxy[name] = panel
    return {
        **old,
        "kind": "resale_tracking_error_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "code_sha256": code,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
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
