"""Check whether mature, non-overlapping local errors justify correcting Z."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from statistics import median

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_rise_diagnostics import gates, joint_summary, summary
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_rise_mass import LEDGER, LEDGER_SHA, diagnostic
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_MATURE_BIAS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "3c7afe6c9c071291f551c92d2f871183762be43840ae21eaed0c12290997dcaf"


def adjust(z: float, errors: list[float]) -> dict[str, float]:
    result = dict.fromkeys("BMNX", z)
    s = direction(z)
    if not errors or not s:
        return result
    if len(errors) != 6:
        raise ValueError("partial bias history")
    new = z + median(errors) / 2
    new_side = direction(new)
    if new_side:
        result["M"] = new
        if new_side == s:
            result["N"] = result["B"] = new
        elif sum(direction(v) == -s for v in errors) >= 4:
            result["X"] = result["B"] = new
    return result


def project(w: dict, history: dict[date, dict]) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    ends = [add_months(m, -1 - i * 6) for i in range(6)]
    sample = []
    if history and min(history) <= ends[-1]:
        sample = [history[d] for d in ends]
        if any(a["label_ready"] >= w["issued_on"] for a in sample):
            raise ValueError("unpublished residual")
    cells = {}
    for k, c in w["cities"].items():
        prior = [a["cities"][k] for a in sample]
        errors = [a["observed_pct"] - a["forecast_pct"]["Z"] for a in prior]
        pct = {j: c["forecast_pct"][j] for j in "UQTDZ"}
        pct.update(adjust(pct["Z"], errors))
        cells[k] = {
            "ranks": c["ranks"],
            "errors": errors,
            "forecast_pct": pct,
            "forecast_sign": {j: direction(v) for j, v in pct.items()},
        }
    return {
        **{k: w[k] for k in DATES},
        "ends": [a["target_month"] for a in sample],
        "cities": cells,
    }


def replay(cal: dict, prior: dict) -> dict:
    rows = []
    history: dict[date, dict] = {}
    for w in prior["windows"]:
        end = date.fromisoformat(w["target_month"] + "-01")
        if history and add_months(max(history), 1) != end:
            raise ValueError("non-consecutive targets")
        call = project(w, history)
        rows.append(score(cal, call, w))
        history[end] = w
    return {**pack(rows, prior), "eligible": summary([w for w in rows if w["ends"]])}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, _, prices, _ = inputs()
    if any(
        ledger[k] != meta[k]
        for k in ("inputs", "code_sha256", "first_retrieval", "retrieval")
    ):
        raise ValueError("changed allocation history")
    meta["inputs"][LEDGER.name] = LEDGER_SHA
    for module in ("run_city_rise_mass", "city_rise_mass", "run_city_mature_bias"):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy = {
        name: {stage: replay(prices[name], prior) for stage, prior in panel.items()}
        for name, panel in ledger["publication_proxy"].items()
    }
    joint = {}
    for stage in ("initial", "revision"):
        ws = join(proxy, stage)
        eligible = [w for w in ws if all(c["errors"] for c in w["cities"].values())]
        joint[stage] = {
            **joint_summary(proxy, stage),
            "eligible": summary(eligible),
            "direction_errors": diagnostic(ws),
        }
    checks = gates(proxy, joint)
    for name in PRIMARY:
        checks[name + "_vs_n"] = (
            proxy[name]["initial"]["all"]["pairs"]["B-N"]["net"] > 0
        )
    return {
        **meta,
        "kind": "resale_mature_bias_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "joint": joint,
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
