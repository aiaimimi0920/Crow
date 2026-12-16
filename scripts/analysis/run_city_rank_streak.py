"""Check four disjoint relative ranks and three strict monthly moves before reversal."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from math import prod

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_amendment_study import build as study
from .city_amendment_study import veto
from .city_barometer import BASKET
from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_sustained_turn import project as sustained

PROTOCOL_SHA = "b7f612c3069e75e346bcd3cf3d772f18494598e2a3351342409ecfb5b4105c7a"
PRIOR = OUTPUT_ROOT / "city-sustained-turn-20261213-v1.json"
PRIOR_SHA = "3d734ef90871cf744791a0ece752c0932e9a5b05a6890c24e7e07e5ca27e47d9"


def products(cal: Calendar, city: str, months: list[date]) -> list[int]:
    raw = [cal[i][1][city] * 10 for i in months]
    if any(v != round(v) or v <= 0 for v in raw):
        raise ValueError("invalid index precision")
    return [prod(round(v) for v in raw[i : i + 6]) for i in range(0, 24, 6)]


def evidence(
    cal: Calendar, ref: Calendar, city: str, side: int, m: date, at: date
) -> dict:
    months = [add_months(m, i) for i in range(-23, 1)]
    if not all(i in cal and cal[i][0] <= at for i in months[-3:]):
        raise ValueError("incomplete recent history")
    streak = all((cal[i][1][city] - 100) * side > 0 for i in months[-3:])
    wins = []
    if all(i in c and c[i][0] <= at for i in months for c in (ref, cal)):
        local = products(cal, city, months)
        peers = [products(ref, k, months) for k in BASKET]
        wins = [sum((x - p[j]) * side > 0 for p in peers) for j, x in enumerate(local)]
    return {"wins": wins, "streak": streak}


def project(cal: Calendar, ref: Calendar, w: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    m = date.fromisoformat(w["reference_month"] + "-01")
    previous = sustained(cal, ref, w)
    result = {}
    for city, c in w["cities"].items():
        old = previous[city]
        flags = dict.fromkeys("BMNX", bool(c["active"] and not old["active"]))
        info = {}
        if old["active"]:
            info = evidence(cal, ref, city, direction(c["forecast_pct"]["Q"]), m, at)
            ranked = bool(info["wins"] and min(info["wins"]) > 8)
            flags.update(B=ranked and info["streak"], N=ranked, X=info["streak"])
        result[city] = {
            **veto(c, flags),
            "relative": info,
            "prior_veto": old["prior_veto"],
            "evidence": old["evidence"],
        }
    return result


def build() -> dict:
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    for k, h in prior["code_sha256"].items():
        _verified(ROOT / k, h)
    doc = study("rank_streak", PROTOCOL_SHA, project)
    doc["inputs"][PRIOR.name] = PRIOR_SHA
    doc["code_sha256"].update(prior["code_sha256"])
    for name, panel in doc["publication_proxy"].items():
        for stage, batch in panel.items():
            previous = prior["publication_proxy"][name][stage]["windows"]
            for w, old in zip(batch["windows"], previous, strict=True):
                if w["issued_on"] != old["issued_on"] or any(
                    c["forecast_pct"]["M"] != old["cities"][city]["forecast_pct"]["B"]
                    for city, c in w["cities"].items()
                ):
                    raise ValueError("changed sustained-turn control")
    proxy = doc["publication_proxy"]
    doc["sensitivity"] = {
        label: paired(
            [
                c
                for p in proxy.values()
                for w in p["initial"]["windows"][-156:]
                if w["origin"][:4] not in years
                for c in w["cities"].values()
            ],
            "B",
            control,
        )
        for label, years, control in (
            ("omit_2022", ("2022",), "M"),
            ("omit_2019_2020", ("2019", "2020"), "T"),
        )
    }
    doc["passed"] = (
        doc["passed"]
        and proxy["external"]["initial"]["all"]["pairs"]["B-M"]["net"] > 0
        and doc["sensitivity"]["omit_2022"]["net"] > 0
        and doc["sensitivity"]["omit_2019_2020"]["net"] >= 0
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
