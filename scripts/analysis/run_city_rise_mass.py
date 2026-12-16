"""Compare market breadth forecasts on identical, already sealed forecast dates."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_rise_diagnostics import gates, joint_summary
from .city_rise_mass import evaluate, project, roll, signals
from .city_turn_gate import score
from .city_weekly_turnover import CITIES
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_RISE_MASS_PROTOCOL_20261213.md"
PROTOCOL_SHA = "bf8ea111321a86101f82536e2a6cc709ef051ed21808c189d1967709342276eb"
LEDGER = OUTPUT_ROOT / "city-rise-allocation-20261213-v1.json"
LEDGER_SHA = "873f0ac094d57f5b0f518767886033c045201e15934267d8142a367efed856ce"


def diagnostic(ws: list[dict]) -> dict:
    def counts(rows: list[dict]) -> dict:
        cells = [c for w in rows for c in w["cities"].values()]
        return {
            "n": len(cells),
            "up": sum(c["observed_sign"] == 1 for c in cells),
            **{
                k: {
                    "miss": sum(
                        c["observed_sign"] == 1 and c["forecast_sign"][k] != 1
                        for c in cells
                    ),
                    "false": sum(
                        c["observed_sign"] == -1 and c["forecast_sign"][k] == 1
                        for c in cells
                    ),
                }
                for k in "ZBMNX"
            },
        }

    others = [
        {**w, "cities": {k: c for k, c in w["cities"].items() if k not in CITIES}}
        for w in ws[-52:-4]
    ]
    return {
        "majority_down": counts(
            [w for w in ws if sum(c["observed_sign"] for c in w["cities"].values()) < 0]
        ),
        "non_donors": counts(others),
        "turn": counts(
            [w for w in others if "2022-10" <= w["origin"][:7] <= "2023-02"]
        ),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    ledger = json.loads(_verified(LEDGER, LEDGER_SHA))
    meta, ref, prices, _ = inputs()
    if any(
        ledger[k] != meta[k]
        for k in ("inputs", "code_sha256", "first_retrieval", "retrieval")
    ):
        raise ValueError("changed allocation inputs")
    meta["inputs"][LEDGER.name] = LEDGER_SHA
    for module in ("run_city_rise_mass", "city_rise_mass"):
        path = f"scripts/analysis/{module}.py"
        meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()

    def initial(name: str) -> list[dict]:
        file = f"city-{name}-20261213-v1.json"
        old = json.loads(_verified(OUTPUT_ROOT / file, meta["inputs"][file]))
        return old["publication_proxy"]["primary"]["initial"]["windows"]

    leads = signals(initial("scenario-shift"), initial("range-equity"))
    history = ledger["publication_proxy"]
    proxy: dict = {k: {} for k in history}
    joint, market, checks = {}, {}, {}
    for stage in ("initial", "revision"):
        base = history["primary"][stage]["windows"]
        fits = roll(
            ref, leads, stage, date.fromisoformat(base[-1]["reference_month"] + "-01")
        )
        for name, p in history.items():
            ws = p[stage]["windows"]
            calls = [project(w, fits) for w in ws]
            rows = [score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)]
            proxy[name][stage] = pack(rows, p[stage])
        joint[stage] = joint_summary(proxy, stage)
        joint[stage]["direction_errors"] = diagnostic(join(proxy, stage))
        market[stage] = evaluate(ref, base, fits)
        for period in ("fitted", "recent"):
            g = market[stage][period]
            checks[stage + "_" + period + "_share"] = all(
                g["full"] < g[k] for k in ("price", "half", "latest")
            )
    checks.update(gates(proxy, joint))
    return {
        **meta,
        "kind": "resale_rise_mass_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "publication_proxy": proxy,
        "market": market,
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
