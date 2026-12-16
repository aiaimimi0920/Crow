"""Filter low-base volume rebounds using published, city-specific levels."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_contract_check import CITIES
from .run_city_contract_transfer import focus as previous
from .run_city_contract_transfer import growth, observations, signals
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_FLOOR_PROTOCOL_20261213.md"
PROTOCOL_SHA = "a1ef111784da6b903594d093882e9ce06ee12ddd6ebae316674896d8484f845f"
PARENT = OUTPUT_ROOT / "city-contract-transfer-20261213-v1.json"
PARENT_SHA = "08fccc330db30058fcbdd9cc0b3314355c7526043dbe46325ffce12ef778d156"
SOURCE = ROOT / "scripts/analysis/run_city_contract_transfer.py"
SOURCE_SHA = "b1470402d77bb16b704f1df038e32ea37ab7aa48e59624a0ce6de323f9dc93ff"
LEVELS = {"北京": ("2020-10-16", 15000), "深圳": ("2023-04-11", 5000)}


def high(k: str, q: dict | None, t: str) -> bool:
    if q is None:
        return False
    published, limit = LEVELS[k]
    if published >= t:
        raise ValueError("unpublished local threshold")
    return q["after"][0] >= 3 * limit


def decide(f: dict, k: str, t: str, group: dict, direct: dict | None) -> dict:
    q = group.get(k)
    x = f["B"]
    eligible = direction(x) < 0
    above = eligible and high(k, q, t)
    active = above and q is not None and q["normalized"]
    joint = active and all(
        group[j] and group[j]["normalized"] and high(j, group[j], t) for j in CITIES
    )
    strict = (
        eligible
        and x == f["Z"] == f["D"]
        and direct
        and direct["normalized"]
        and high(k, direct, t)
    )
    prior = eligible and x == f["Z"] == f["D"] and q and q["normalized"]
    return forecast(
        f,
        (active, above, joint),
        quantity=q,
        direct_pct=-x / 2 if strict else x,
        prior_pct=-x / 2 if prior else x,
    )


def excluded(ws: list[dict], k: str) -> dict:
    rows = []
    for w in ws:
        c = w["cities"][k]
        x = c["prior_pct"]
        if x != c["forecast_pct"]["B"]:
            rows.append(
                {
                    **c,
                    "forecast_sign": {**c["forecast_sign"], "prior": direction(x)},
                    "forecast_pct": {**c["forecast_pct"], "prior": x},
                }
            )
    return paired(rows, "B", "prior")


def focus(ws: list[dict]) -> dict:
    out = previous(ws)
    block = ws[-34:]
    for period, rows in (
        ("all", block),
        ("early", block[:18]),
        ("prior", block[18:]),
        ("without_rally", block[:-5]),
        ("rally", block[-5:]),
    ):
        for k in CITIES:
            out[period][k]["filtered"] = excluded(rows, k)
    return out


def build() -> dict:
    _verified(SOURCE, SOURCE_SHA)
    prior = json.loads(_verified(PARENT, PARENT_SHA))
    data = observations()

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        group = signals(data, t) if "2023-07-12" <= t <= "2026-04-12" else {}
        return {
            k: decide(
                c["forecast_pct"],
                k,
                t,
                group,
                growth(data[k], t, True) if k in group else None,
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_contract_floor", rule, focus)
    for path, h in prior["code_sha256"].items():
        _verified(ROOT / path, h)
        doc["code_sha256"][path] = h
    doc["code_sha256"][SOURCE.relative_to(ROOT).as_posix()] = SOURCE_SHA
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    for stage, g in doc["joint"].items():
        for name, p in doc["publication_proxy"].items():
            old = prior["publication_proxy"][name][stage]["windows"]
            for w, u in zip(p[stage]["windows"], old, strict=True):
                if w["origin"] != u["origin"] or any(
                    c["prior_pct"] != u["cities"][k]["forecast_pct"]["B"]
                    or c["quantity"] != u["cities"][k]["quantity"]
                    for k, c in w["cities"].items()
                ):
                    raise ValueError("changed historical growth rule")
        for period in ("early", "all", "without_rally"):
            for k, r in g["focus"][period].items():
                b = r["changes"]["B"]
                checks[f"{stage}_{period}_{k}"] = (
                    b["net"] >= int(stage == "initial" and period != "early")
                    and b["mae_delta_pp"] <= 0
                )
    return {
        **doc,
        "passed": all(checks.values()),
        "levels": LEVELS,
        "verified_on": "2026-12-13",
        **{
            k: prior[k]
            for k in (
                "early_sha256",
                "supplement_sha256",
                "shenzhen_sha256",
                "beijing_sha256",
            )
        },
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
