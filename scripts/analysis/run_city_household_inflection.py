"""Check simultaneous household inflections rather than extrapolating annual declines."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_breadth_trend import DATES
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_household_source import PROTOCOL as PARENT_PROTOCOL
from .city_reversal_metrics import paired
from .city_rise_diagnostics import gates, joint_summary
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_household_lead import SOURCE, SOURCE_SHA, signal
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_rise_mass import diagnostic

PROTOCOL = PARENT_PROTOCOL.with_name("CITY_HOUSEHOLD_INFLECTION_PROTOCOL_20261213.md")
PROTOCOL_SHA = "b2883b68a6e102081045803d9ad6026392126177db95b89bc9b91e1beded0916"
LEDGER = OUTPUT_ROOT / "city-household-lead-20261213-v1.json"
LEDGER_SHA = "746c8aa38ffb80307fd10bde98b9b3d2aa2a0b11dc1af8704f9af51860223677"


def changes(reports: dict, at: date) -> dict | None:
    pair = signal(reports, at)
    if pair is None:
        return None
    d = add_months(at.replace(day=1), -6)
    key = f"{d.year}Q{(d.month - 1) // 3 + 1}"
    if key not in reports or reports[key]["published_at"][:10] >= str(at):
        return None
    older = reports[key]["tenths_pct"]
    if older["purchase"] is None:
        return None
    now = reports[pair["reports"][0]]["tenths_pct"]
    delta = {k: now[k] - older[k] for k in pair["delta"]}
    return {
        **pair,
        "reports": [*pair["reports"], key],
        "quarter_delta": delta,
        "ready": max(pair["ready"], reports[key]["published_at"][:10]),
    }


def decide(c: dict, a: dict | None) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("BMNX", z))
    s = direction(z)
    if a and all(x * s < 0 for x in a["quarter_delta"].values()):
        local = direction(pct["U"]) == -s
        if local:
            pct["M"] = -z / 2
        if all(x * s > 0 for x in a["delta"].values()):
            pct["N"] = -z / 2
            if local:
                pct["B"] = -z / 2
            if c["pace"] == -s:
                pct["X"] = -z / 2
    return {
        "ranks": {},
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(w: dict, reports: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    if signal(reports, at) != w["lead"]:
        raise ValueError("changed year comparison")
    a = changes(reports, at)
    return {
        **{k: w[k] for k in DATES},
        "lead": a,
        "cities": {k: decide(c, a) for k, c in w["cities"].items()},
    }


def audit(ws: list[dict]) -> dict:
    eligible = [w for w in ws if w["lead"]]
    groups: dict = {}
    first = []
    seen: set[str] = set()
    reversals = {}
    for w in eligible:
        a = w["lead"]
        seen.update(a["reports"])
        q = a["reports"][0]
        if q not in groups:
            first.extend(w["cities"].values())
        groups.setdefault(q, []).extend(w["cities"].values())
        for s in (-1, 1):
            if all(x * s < 0 for x in a["delta"].values()) and all(
                x * s > 0 for x in a["quarter_delta"].values()
            ):
                reversals[q] = s

    def subset(start: str, end: str) -> list[dict]:
        return [
            c
            for w in ws
            if start <= w["origin"][:7] <= end
            for c in w["cities"].values()
        ]

    periods = {
        "winter": subset("2022-10", "2023-02"),
        "spring": subset("2023-04", "2023-06"),
        "outside": [
            c
            for w in ws
            if w["origin"][:4] not in ("2022", "2023")
            for c in w["cities"].values()
        ],
    }
    return {
        "months": len(eligible),
        "quarters": len(groups),
        "reversals": reversals,
        "first": paired(first, "B", "Z"),
        "by_report": {
            q: {k: paired(cs, k, "Z") for k in "BMNX"} for q, cs in groups.items()
        },
        "periods": {
            p: {k: paired(cs, k, "Z") for k in "BMNX"} for p, cs in periods.items()
        },
        "omit_report": {
            q: paired(
                [
                    c
                    for w in eligible
                    if q not in w["lead"]["reports"]
                    for c in w["cities"].values()
                ],
                "B",
                "Z",
            )["net"]
            for q in sorted(seen)
        },
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, LEDGER_SHA))
    reports = {
        r["quarter"]: r for r in json.loads(_verified(SOURCE, SOURCE_SHA))["sources"]
    }
    meta, _, prices, _ = inputs()
    for key, h in parent["code_sha256"].items():
        _verified(ROOT / key, h)
    for key, h in parent["inputs"].items():
        _verified(OUTPUT_ROOT / key, h)
    if meta["retrieval"] != parent["retrieval"]:
        raise ValueError("changed retrieval clock")
    meta.update(
        inputs={**parent["inputs"], LEDGER.name: LEDGER_SHA},
        first_retrieval=parent["first_retrieval"],
        code_sha256=parent["code_sha256"],
        source_sha256=parent["source_sha256"],
    )
    path = "scripts/analysis/run_city_household_inflection.py"
    meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    prior = parent["publication_proxy"]
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            calls = [project(w, reports) for w in ws]
            results = [
                score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)
            ]
            proxy[name][stage] = {**pack(results, p[stage]), "survey": audit(results)}
        combined = join(proxy, stage)
        for w, origin in zip(
            combined, proxy["primary"][stage]["windows"][-len(combined) :], strict=True
        ):
            if w["origin"] != origin["origin"]:
                raise ValueError("changed joint clock")
            w["lead"] = origin["lead"]
        joint[stage] = {
            **joint_summary(proxy, stage),
            "survey": audit(combined),
            "direction_errors": diagnostic(combined),
        }
    checks = gates(proxy, joint)
    for name in (*PRIMARY, "joint"):
        p = joint if name == "joint" else proxy[name]
        checks[name + "_drop_report"] = (
            min(p["initial"]["survey"]["omit_report"].values()) > 0
        )
    checks["outside"] = joint["initial"]["survey"]["periods"]["outside"]["B"]["net"] > 0
    return {
        **meta,
        "kind": "resale_household_inflection_v1",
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
