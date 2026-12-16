"""Paired seasonal contrast of matured same-city peer forecast errors."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from statistics import mean, median

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_reversal_metrics import paired
from .run_city_newhome_flow import LEDGER, LEDGER_SHA
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ANNUAL_CONTRAST_PROTOCOL_20261213.md"
PROTOCOL_SHA = "9c56588c12f7230075609a1cb99a6ebf013cae0f888d276005f6f481219a8954"


def lagged(history: dict, city: str, origin: date, at: str) -> list[float]:
    residuals = []
    for months in range(12, 67, 6):
        prior = history.get(str(add_months(origin, -months)))
        if prior is None:
            return []
        if (
            prior["label_ready"] >= at
            or prior["target_month"] != str(add_months(origin, 6 - months))[:7]
        ):
            raise ValueError("unavailable or misaligned historical label")
        c = prior["cities"][city]
        residuals.append(c["observed_pct"] - c["forecast_pct"]["B"])
    return residuals


def decide(f: dict, errors: list[float]) -> dict:
    x = f["B"]
    s = direction(x)
    pct = {k: f[k] for k in "UQTDZ"}
    pct.update(dict.fromkeys("XBMN", x))
    same = x
    contrast = None
    if errors:
        if len(errors) != 10:
            raise ValueError("five complete pairs required")
        a = errors[::2]
        contrasts = [(u - v) / 2 for u, v in zip(a, errors[1::2], strict=True)]
        contrast = median(contrasts)
        if direction(x + contrast) * s > 0:
            same = x + contrast
        for key, values in (("B", contrasts), ("M", a), ("N", contrasts)):
            cross = direction(x + median(values)) * s < 0
            consistent = sum(direction(v) * s < 0 for v in values) >= 4
            if cross and (key == "N" or consistent):
                pct[key] = -x / 2
    return {
        "ranks": {},
        "contrast_pp": contrast,
        "same_side_pct": same,
        "forecast_pct": pct,
        "forecast_sign": {k: direction(v) for k, v in pct.items()},
    }


def subset(ws: list[dict], city: str | None = None) -> dict:
    cs = [c for w in ws for k, c in w["cities"].items() if city is None or k == city]
    eligible = [c for c in cs if c["contrast_pp"] is not None]
    return {
        "n": len(cs),
        "eligible": len(eligible),
        "changes": {k: paired(cs, k, "X") for k in "BMN"},
        "sides": {
            str(s): paired([c for c in cs if c["observed_sign"] == s], "B", "X")
            for s in (-1, 1)
        },
        "mae_same_side_delta_pp": mean(
            abs(c["same_side_pct"] - c["observed_pct"])
            - abs(c["forecast_pct"]["X"] - c["observed_pct"])
            for c in cs
        ),
    }


def focus(ws: list[dict]) -> dict:
    return {
        "common": subset(ws),
        "recent": subset(ws[-70:]),
        "2022_2025": subset([w for w in ws if "2022" <= w["origin"][:4] <= "2025"]),
        "last_five": subset(ws[-5:]),
        "without_last_five": subset(ws[:-5]),
        "beijing": subset(ws, "北京"),
        "beijing_last_five": subset(ws[-5:], "北京"),
    }


def build() -> dict:
    prior = json.loads(_verified(LEDGER, LEDGER_SHA))["publication_proxy"]
    history = {}
    for panel in prior.values():
        for stage in ("initial", "revision"):
            ws = panel[stage]["windows"]
            index = {w["origin"]: w for w in ws}
            for city in ws[0]["cities"]:
                history[stage, city] = index

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        origin = date.fromisoformat(w["origin"])
        at = w["issued_on"]
        stage = "initial" if at == w["origin"] else "revision"
        return {
            city: decide(
                c["forecast_pct"], lagged(history[stage, city], city, origin, at)
            )
            for city, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_annual_contrast", rule, focus)
    for panel in doc["publication_proxy"].values():
        for stage in ("initial", "revision"):
            group = panel[stage]
            group["contrast"] = {
                k: subset(v)
                for k, v in (
                    ("all", group["windows"]),
                    ("recent", group["windows"][-70:]),
                )
            }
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
