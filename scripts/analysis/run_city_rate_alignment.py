"""Test two monthly majorities and the latest rate move against stock-only flips."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_amendment_study import build as study
from .city_amendment_study import veto
from .city_barometer import votes
from .city_breadth_trend import DATES
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_five_panels import PRIMARY
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_sustained_turn import project as sustained

PROTOCOL_SHA = "2783b058485c0cc95368d866ad8d9d65a660b7f24d23e829f50713df3b896937"
PARENTS = {
    "city-sustained-turn-20261213-v1.json": "3d734ef90871cf744791a0ece752c0932e9a5b05a6890c24e7e07e5ca27e47d9",
    "city-cut-response-20261213-v1.json": "58bf9210505fba2923cb13df518ffb474d76b93be1a4481dc65a9e35bbe977b5",
}


def project(cal: Calendar, ref: Calendar, w: dict, rate: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    if (
        rate["state"] != "unavailable"
        and max(rate["available_on"], rate["latest"]) >= w["issued_on"]
    ):
        raise ValueError("late rate")
    m = date.fromisoformat(w["reference_month"] + "-01")
    months = [votes(ref, add_months(m, lag), at) for lag in (-1, 0)]
    previous = sustained(cal, ref, w)
    result = {}
    for city, c in w["cities"].items():
        old = previous[city]
        flags = dict.fromkeys("BMNX", bool(c["active"] and not old["active"]))
        if c["active"] == "S":
            side = direction(c["forecast_pct"]["Q"])
            key = "up" if side > 0 else "down"
            majority = all(v is not None and v[key] > 8 for v in months)
            aligned = rate["state"] == ("cut" if side > 0 else "hike")
            flags.update(B=majority and aligned, N=aligned, X=majority)
        result[city] = {
            **veto(c, flags),
            "evidence": old["evidence"],
            "prior_veto": old["prior_veto"],
            "months": months if c["active"] == "S" else None,
        }
    return result


def compare(batch: dict, prior: dict, rates: dict) -> dict:
    groups: dict[str, list] = {"benchmark": [], "lpr": [], "omit_2015": []}
    for w, old, r in zip(
        batch["windows"], prior["windows"], rates["windows"], strict=True
    ):
        if any(w[k] != old[k] or w[k] != r[k] for k in DATES):
            raise ValueError("mismatched rate or control dates")
        rate = r["rate"]
        w["rate"] = rate
        for city, c in w["cities"].items():
            f = c["forecast_pct"]
            if (
                f["M"] != old["cities"][city]["forecast_pct"]["B"]
                or f["Q"] != r["cities"][city]["forecast_pct"]["Q"]
            ):
                raise ValueError("changed control forecast")
            groups[rate["series"]].append(c)
            if w["origin"][:4] != "2015":
                groups["omit_2015"].append(c)
    return {k: paired(cs, "B", "M") for k, cs in groups.items()}


def build() -> dict:
    prior, cut = [json.loads(_verified(OUTPUT_ROOT / p, h)) for p, h in PARENTS.items()]
    for parent in (prior, cut):
        for key, root in (("code_sha256", ROOT), ("inputs", OUTPUT_ROOT)):
            for p, h in parent[key].items():
                _verified(root / p, h)
    rates = {
        tuple(w[k] for k in DATES): w["rate"]
        for stage in cut["publication_proxy"]["primary"].values()
        for w in stage["windows"]
    }

    def call(cal: Calendar, ref: Calendar, w: dict) -> dict:
        return project(cal, ref, w, rates[tuple(w[k] for k in DATES)])

    doc = study("rate_alignment", PROTOCOL_SHA, call)
    for parent in (prior, cut):
        if doc["retrieval"] != parent["retrieval"]:
            raise ValueError("changed retrieval boundary")
        for key in ("code_sha256", "inputs", "first_retrieval"):
            if any(doc[key].setdefault(k, v) != v for k, v in parent[key].items()):
                raise ValueError("inconsistent parent metadata")
    doc["inputs"].update(PARENTS)
    for name, panel in doc["publication_proxy"].items():
        for stage, batch in panel.items():
            batch["increment"] = compare(
                batch,
                prior["publication_proxy"][name][stage],
                cut["publication_proxy"][name][stage],
            )
        initial = panel["initial"]
        doc["checks"][name].update(
            beat_sustained=initial["all"]["pairs"]["B-M"]["net"] > 0,
            omit_2015=initial["increment"]["omit_2015"]["net"] > 0,
        )
    doc["passed"] = doc["passed"] and all(
        all(doc["checks"][k].values()) for k in PRIMARY
    )
    return doc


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
