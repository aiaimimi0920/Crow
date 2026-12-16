"""Audit the incremental value of donor-city relative strength versus breadth."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_barometer import BASKET, calendars
from .city_barometer_source import TARGETS, panel
from .city_calibration_panel import calendar
from .city_decay_stability import DRAWS, SEED
from .city_direction import records
from .city_direction_metrics import error, hit, scores
from .city_region_metrics import contrasts
from .city_relative import GAP, replay
from .city_reversal_metrics import paired
from .city_rolling import EPSILON_PP
from .city_transfer import external
from .city_transfer_tables import EXTERNAL
from .city_turn_gate import checks
from .run_city_regime import _verified
from .run_city_turn_gate import (
    AS_OF,
    BAROMETER,
    BASE,
    CUTOFF,
    DATA,
    FRESH,
    PREVIOUS,
    REGIONAL,
    SOURCE,
    inputs,
)

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RELATIVE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "313707fadedb3759fd092ab33830d2f9a37a8369dd7c65e2b7bc6a106927d000"
PRIOR = OUTPUT_ROOT / "city-turn-gate-20261213-v1.json"
PRIOR_SHA = "9db503cbdfcff059871360186d246d20f60845d551e34dc8cc10f79d6672d6be"
PAIRS = ("H-U", "H-F", "H-S", "S-U", "F-U")


def pairs(cs: list[dict]) -> dict:
    return {p: paired(cs, p[0], p[2]) for p in PAIRS}


def summary(rows: list[dict]) -> dict:
    if not rows or any(w["cities"].keys() != rows[0]["cities"].keys() for w in rows):
        raise ValueError("unbalanced relative panel")
    days = [w["origin"] for w in rows]
    months = [list(w["cities"].values()) for w in rows]
    cells = [c for m in months for c in m]
    totals = {
        k: np.array(
            [[sum(hit(c, k) for c in m), sum(error(c, k) for c in m)] for m in months]
        )
        for k in ("U", "F", "H", "S")
    }
    changes = {p: totals[p[0]] - totals[p[2]] for p in PAIRS}
    return {
        "n": len(cells),
        "first": days[0],
        "scores": {k: scores(cells, k) for k in totals},
        "pairs": pairs(cells),
        "by_truth": {
            str(s): pairs([c for c in cells if c["observed_sign"] == s])
            for s in (-1, 0, 1)
        },
        "from_u": {
            str(s): pairs([c for c in cells if c["forecast_sign"]["U"] == s])
            for s in (-1, 1)
        },
        "by_city": {
            k: pairs([w["cities"][k] for w in rows]) for k in rows[0]["cities"]
        },
        "omit_year": {
            y: {
                p: int(a[[d[:4] != y for d in days], 0].sum())
                for p, a in changes.items()
            }
            for y in sorted({d[:4] for d in days})
        },
        "intervals": contrasts(changes, days, len(cells)),
    }


def decision(result: dict) -> dict:
    gates = checks(result, "H")
    g = result["initial"]["all"]["scores"]
    gates["relative_gain"] = (
        g["H"]["hits"] > g["S"]["hits"]
        and g["H"]["mae_pp"] <= g["S"]["mae_pp"] + EPSILON_PP
    )
    return gates


def evaluate(rows: list[dict], primary: bool, old: dict) -> dict:
    length = 175 if primary else 156
    expected = [
        str(add_months(date(2026, 4, 12), i + 1 - length)) for i in range(length)
    ]
    if [r["origin"] for r in rows] != expected:
        raise ValueError("changed relative calendar")
    out: dict = {"windows": rows}
    for key, ws in (
        ("all", rows),
        ("matched", rows[-156:]),
        ("recent", rows[-70:]),
        ("fitted", [w for w in rows if w["fit"] is not None]),
    ):
        if key == "matched" and not primary:
            continue
        out[key] = summary(ws)
        if key != "fitted" and any(
            out[key]["scores"][k] != old[key]["scores"][k] for k in ("U", "F")
        ):
            raise ValueError("changed baseline scores")
    return out


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(PRIOR, PRIOR_SHA))
    data, hashes, code = inputs()
    if old["inputs"] != hashes or old["code_sha256"] != code:
        raise ValueError("unexpected upstream evidence")
    for module in ("city_relative", "run_city_relative"):
        path = f"scripts/analysis/{module}.py"
        code[path] = sha256((ROOT / path).read_bytes()).hexdigest()
    ref, actual = calendars(data[DATA.name]["sources"], data[REGIONAL.name]["sources"])
    targets = {
        "primary": (
            TRAIN_CITIES,
            calendar(
                records(data[PREVIOUS.name]["sources"], AS_OF), "publication_proxy"
            ),
        ),
        "external": (
            EXTERNAL,
            external(data[SOURCE.name]["sources"], "publication_proxy", CUTOFF)[0],
        ),
        "replication": (
            TARGETS,
            panel(data[FRESH.name]["sources"], "publication_proxy")[0],
        ),
    }
    proxy: dict[str, dict] = {}
    first_actual = min(day for day, _ in actual.values())
    for name, (cities, prices) in targets.items():
        extra = name == "replication"
        src = data[BASE.name if extra else BAROMETER.name]["publication_proxy"]
        proxy[name] = {}
        for stage in GAP:
            prior = (src if extra else src[name])[stage]["windows"]
            if old["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= str(first_actual) for w in prior):
                raise ValueError("reassess true-day availability")
            rows = replay(prices, ref, cities, stage, prior)
            proxy[name][stage] = evaluate(
                rows, name == "primary", old["publication_proxy"][name][stage]
            )
    gates = {name: decision(p) for name, p in proxy.items()}
    return {
        "kind": "resale_within_month_donor_transfer_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**hashes, PRIOR.name: PRIOR_SHA},
        "code_sha256": code,
        "donors": BASKET,
        "first_donor_retrieval": str(first_actual),
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": old["retrieval"],
        "publication_proxy": proxy,
        "sensitivity_only": ["replication"],
        "checks": gates,
        "passed": all(all(gates[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"], result["checks"])


if __name__ == "__main__":
    main()
