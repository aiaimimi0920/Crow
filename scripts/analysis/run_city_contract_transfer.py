"""Time transfer of the unmodified Beijing and Shenzhen contract-volume rule."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_contract_check import (
    BEIJING,
    BJ_SHA,
    CITIES,
    SHENZHEN,
    SZ_SHA,
    working_days,
)
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CONTRACT_TRANSFER_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e96c1cd9a795996d24f1b640933a0a3fcd842f583427c43c73588ca04e7b11c9"
PARENT = OUTPUT_ROOT / "city-contract-check-20261213-v2.json"
PARENT_SHA = "46ccbfaa3dc7bf1f1c2f4df37704b0491e6e733ef25aba35ea47432b35bdd21c"
SOURCE = ROOT / "scripts/analysis/run_city_contract_check.py"
SOURCE_SHA = "14c50360f6df7d8ca617cc11dc5d4cd879442b75b991595dc25514e965868063"
SUPPLEMENT = ROOT / "docs/analysis/six-month/CITY_BEIJING_SEASON_SOURCES_20261213.csv"
SUPPLEMENT_SHA = "5efdd46b4239bd94d49b2acba7555aee85d25e4ee3b18ac05bc3c0afa1c43954"
EARLY = ROOT / "docs/analysis/six-month/CITY_CONTRACT_TRANSFER_SOURCES_20261213.csv"
EARLY_SHA = "4a2dc45feb19f389193ed3a8637045b1e823db0a496beeea9d4172c9e5445944"
# State Council 2023 and 2024 calendars: Jan 2023 through Jun 2024.
EARLY_DAYS = (18, 20, 23, 20, 21, 21, 21, 23, 20, 19, 22, 21, 22, 18, 21, 22, 21, 19)


def observations() -> dict:
    def rows(path: Path, h: str) -> list[dict]:
        return list(csv.DictReader(_verified(path, h).decode().splitlines()))

    bj = rows(BEIJING, BJ_SHA) + [
        r for r in rows(SUPPLEMENT, SUPPLEMENT_SHA) if r["attribution"] == "signed"
    ]
    sz = rows(SHENZHEN, SZ_SHA) + rows(EARLY, EARLY_SHA)
    data: dict = {k: {} for k in CITIES}
    for k, records in zip(CITIES, (bj, sz), strict=True):
        for r in records:
            m = date.fromisoformat(r["observation_month"] + "-01")
            if m < date(2023, 1, 1):
                continue
            if int(r["units"]) <= 0 or date.fromisoformat(
                r["public_by_day"]
            ) < add_months(m, 1):
                raise ValueError("invalid monthly record")
            if k == "深圳" and r["verification"] not in ("indexed", "direct"):
                raise ValueError("unverified bulletin")
            data[k].setdefault(m, []).append(r)
    return data


def days(m: date, at: str) -> int:
    if m >= date(2024, 7, 1):
        return working_days(m, at)
    if (
        m < date(2023, 1, 1)
        or m.day != 1
        or str(add_months(m, 1)) > at
        or at <= ("2022-12-08" if m.year == 2023 else "2023-10-25")
    ):
        raise ValueError("calendar not available")
    return EARLY_DAYS[(m.year - 2023) * 12 + m.month - 1]


def growth(records: dict, t: str, direct: bool = False) -> dict | None:
    first = date.fromisoformat(t).replace(day=1)
    totals = []
    for start in (-6, -3):
        triple = [add_months(first, start + j) for j in range(3)]
        visible = [
            [
                int(r["units"])
                for r in records.get(m, ())
                if r["public_by_day"] < t
                and not (direct and r.get("verification") == "indexed")
            ]
            for m in triple
        ]
        if not all(visible):
            return None
        totals.append(
            [
                sum(map(min, visible)),
                sum(map(max, visible)),
                sum(days(m, t) for m in triple),
            ]
        )
    old, new = totals
    return {
        "before": old,
        "after": new,
        "normalized": new[0] * old[2] > old[1] * new[2],
        "raw": new[0] > old[1],
    }


def signals(data: dict, t: str) -> dict:
    return {k: growth(data[k], t) for k in CITIES}


def decide(f: dict, k: str, group: dict, direct: dict | None) -> dict:
    q = group.get(k)
    x = f["B"]
    if q is None or direction(x) >= 0:
        return forecast(f, (False, False, False), quantity=q, direct_pct=x)
    gain = q["normalized"]
    both = gain and all(group.get(j) and group[j]["normalized"] for j in CITIES)
    strict = x == f["Z"] == f["D"] and direct and direct["normalized"]
    out = forecast(f, (gain, q["raw"], both), quantity=q)
    y = -x / 2 if strict else x
    out["direct_pct"] = y
    return out


def evaluate(rows: list[dict], k: str) -> dict:
    cells = [w["cities"][k] for w in rows]
    separate = []
    next_index = 0
    for i, c in enumerate(cells):
        if i >= next_index and c["forecast_sign"]["X"] != c["forecast_sign"]["B"]:
            separate.append(c)
            next_index = i + 6
    direct = [
        {
            **c,
            "forecast_sign": {
                "B": direction(c["direct_pct"]),
                "X": c["forecast_sign"]["X"],
            },
            "forecast_pct": {"B": c["direct_pct"], "X": c["forecast_pct"]["X"]},
        }
        for c in cells
    ]
    return {
        "n": len(cells),
        "volume": sum(c["quantity"] is not None for c in cells),
        "missed": sum(
            c["observed_sign"] > 0 and c["forecast_sign"]["X"] < 0 for c in cells
        ),
        "changes": {v: paired(cells, v, "X") for v in "BMN"},
        "sides": {
            str(v): paired([c for c in cells if c["observed_sign"] == v], "B", "X")
            for v in (-1, 1)
        },
        "direct": paired(direct, "B", "X"),
        "separate": paired(separate, "B", "X"),
    }


def focus(ws: list[dict]) -> dict:
    rows = ws[-34:]
    if rows[0]["origin"] != "2023-07-12" or rows[18]["origin"] != "2025-01-12":
        raise ValueError("shifted time split")
    return {
        key: {k: evaluate(period, k) for k in CITIES}
        for key, period in (
            ("all", rows),
            ("early", rows[:18]),
            ("prior", rows[18:]),
            ("without_rally", rows[:-5]),
            ("rally", rows[-5:]),
        )
    }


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
                group,
                growth(data[k], t, True) if k in group else None,
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_contract_transfer", rule, focus)
    for path, h in prior["code_sha256"].items():
        _verified(ROOT / path, h)
        doc["code_sha256"][path] = h
    doc["code_sha256"][SOURCE.relative_to(ROOT).as_posix()] = SOURCE_SHA
    doc["inputs"][PARENT.name] = PARENT_SHA
    checks = doc["checks"]
    for stage, g in doc["joint"].items():
        for name, p in doc["publication_proxy"].items():
            old = prior["publication_proxy"][name][stage]["windows"][-16:]
            for w, u in zip(p[stage]["windows"][-16:], old, strict=True):
                if w["origin"] != u["origin"] or any(
                    c["forecast_pct"]["B"] != u["cities"][k]["forecast_pct"]["M"]
                    for k, c in w["cities"].items()
                ):
                    raise ValueError("failed to reproduce contract rule")
        for period in ("early", "all", "without_rally"):
            for k, r in g["focus"][period].items():
                b = r["changes"]["B"]
                checks[f"{stage}_{period}_{k}"] = (
                    b["net"] >= int(stage == "initial") and b["mae_delta_pp"] <= 0
                )
    return {
        **doc,
        "passed": all(checks.values()),
        "early_sha256": EARLY_SHA,
        "supplement_sha256": SUPPLEMENT_SHA,
        "shenzhen_sha256": SZ_SHA,
        "beijing_sha256": BJ_SHA,
        "verified_on": "2026-12-13",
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
