"""Stability of original Z decisions across an extra visible housing bulletin."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_barometer import votes
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_reversal_metrics import paired
from .city_rise_diagnostics import gates, joint_summary
from .city_turn_gate import score
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_rise_allocation import inputs, pack
from .run_city_weekly_turnover import DOCS

PROTOCOL = DOCS / "CITY_FLIP_EVIDENCE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "67038074bc21804bde16bca542a2b928f6a473ad7244f2953ebfe0255bc02157"


def decide(c: dict, old: int | None, local: int, market: int | None) -> dict:
    pct = {k: c["forecast_pct"][k] for k in "UQTDZ"}
    z = pct["Z"]
    pct.update(dict.fromkeys("BMNX", z))
    s = direction(z)
    if old is None:
        state = "no_prior"
    elif not s:
        state = "flat_now"
    elif not old:
        state = "flat_before"
    elif s == old:
        state = "same"
    elif market is None:
        state = "no_reference"
    else:
        state = f"flip_{int(local == s)}{int(market == s)}"
        if local != s:
            pct["M"] = -z / 2
        if market != s:
            pct["N"] = -z / 2
        if local != s and market != s:
            pct["B"] = -z / 2
        if local == market == old:
            pct["X"] = -z / 2
    return {
        "ranks": {},
        "old": old,
        "local": local,
        "state": state,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def project(
    cal: Calendar, ref: Calendar, w: dict, before: dict | None, stage: str
) -> dict:
    m = date.fromisoformat(w["reference_month"] + "-01")
    at = date.fromisoformat(w["issued_on"])
    origin = date.fromisoformat(w["origin"])
    gap = {"initial": 1, "revision": 0}[stage]
    if add_months(m, 1 + gap) != origin.replace(day=1) or at.replace(
        day=1
    ) != origin.replace(day=1):
        raise ValueError("unexpected visible month")
    if before and (
        before["issued_on"] >= w["issued_on"]
        or before["origin"] != str(add_months(origin, -gap))
        or before["issued_on"] != before["origin"]
        or before["reference_month"] != str(add_months(m, -1))[:7]
        or before["target_month"] != str(add_months(origin, 6 - gap))[:7]
    ):
        raise ValueError("unexpected previous decision")
    published, prices = cal[m]
    if published > at:
        raise ValueError("unpublished local price")
    ballot = votes(ref, m, at)
    r = direction(ballot["up"] - ballot["down"]) if ballot else None
    cells = {}
    for k, c in w["cities"].items():
        old = before["cities"][k]["forecast_sign"]["Z"] if before else None
        cells[k] = decide(c, old, direction(prices[k] - 100), r)
    return {
        **{k: w[k] for k in DATES},
        "previous": before["issued_on"] if before else None,
        "ballot": ballot,
        "cities": cells,
    }


def audit(ws: list[dict]) -> dict:
    groups: dict = {}
    first = []
    last: dict[str, date] = {}
    for w in ws:
        t = date.fromisoformat(w["origin"])
        for k, c in w["cities"].items():
            groups.setdefault(c["state"], []).append(c)
            if c["forecast_sign"]["B"] != c["forecast_sign"]["Z"] and (
                k not in last or add_months(last[k], 6) <= t
            ):
                first.append(c)
                last[k] = t
    return {
        "first": paired(first, "B", "Z"),
        "groups": {
            k: {
                "n": len(cs),
                "z_hits": sum(
                    c["forecast_sign"]["Z"] == c["observed_sign"] for c in cs
                ),
                "old_hits": sum(c["old"] == c["observed_sign"] for c in cs),
                "change": paired(cs, "B", "Z"),
            }
            for k, cs in groups.items()
        },
    }


def diagnostics(ws: list[dict]) -> dict:
    return {"all": audit(ws), "recent": audit(ws[-70:])}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    meta, ref, prices, prior = inputs()
    path = "scripts/analysis/run_city_flip_evidence.py"
    meta["code_sha256"][path] = sha256((ROOT / path).read_bytes()).hexdigest()
    proxy: dict = {k: {} for k in prior}
    joint = {}
    for stage in ("initial", "revision"):
        for name, p in prior.items():
            ws = p[stage]["windows"]
            initial = p["initial"]["windows"]
            previous = [None, *initial[:-1]] if stage == "initial" else initial
            calls = [
                project(prices[name], ref, w, b, stage)
                for w, b in zip(ws, previous, strict=True)
            ]
            results = [
                score(prices[name], c, w) for c, w in zip(calls, ws, strict=True)
            ]
            proxy[name][stage] = {
                **pack(results, p[stage]),
                "evidence": diagnostics(results),
            }
        joint[stage] = {
            **joint_summary(proxy, stage),
            "evidence": diagnostics(join(proxy, stage)),
        }
    checks = gates(proxy, joint)
    return {
        **meta,
        "kind": "resale_flip_evidence_v1",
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
