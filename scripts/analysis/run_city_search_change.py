"""Paired change in search pressure, with a separate fixed-budget review list."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256
from statistics import mean

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_dual_study import build as replay
from .city_reversal_metrics import paired
from .run_city_regime import _verified
from .run_city_search_pressure import CATALOG_SHA, FACTS_SHA, decide, ranks, sources

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_SEARCH_CHANGE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "bfe061feebe6f8e8ec5715fb496c9b6a824bec55c80874c62e99889a7dc2907d"
SOURCE = ROOT / "scripts/analysis/run_city_search_pressure.py"
SOURCE_SHA = "db53bfe4ca1bb055b4b0168e5edcb8812c869f5228fce18b8e1202e7bb653e43"
KEYS = ("change", "level", "mild")


def consecutive(signals: dict) -> dict:
    result = {}
    for day, now in signals.items():
        prev = signals.get(str(add_months(date.fromisoformat(day), -1)), {})
        names = sorted(now.keys() & prev.keys())
        values = {k: (now[k]["g_bp"], now[k]["l_bp"]) for k in names}
        changes = {
            k: (g - prev[k]["g_bp"], l - prev[k]["l_bp"])
            for k, (g, l) in values.items()
        }
        delta = ranks(changes)
        if delta:
            level = ranks(values)
            result[day] = {k: (delta[k], level[k]) for k in names}
    return result


def watch(cities: dict, omit: tuple[str, ...]) -> dict:
    scores: dict[str, dict] = {}
    for city, c in cities.items():
        if city in omit or c["forecast_sign"]["X"] >= 0 or not c["pressure"]:
            continue
        scores[city] = {
            "change": c["pressure"]["g_votes"] + c["pressure"]["l_votes"],
            "level": c["level"]["g_votes"] + c["level"]["l_votes"],
            "mild": c["forecast_pct"]["X"],
        }

    def shortlist(key: str) -> list[str]:
        ranked = sorted(scores, key=lambda city: (-scores[city][key], city))
        return ranked[: len(scores) // 4]

    lists = {k: shortlist(k) for k in KEYS}
    ups = {city for city in scores if cities[city]["observed_sign"] > 0}
    downs = {city for city in scores if cities[city]["observed_sign"] < 0}
    out = {}
    for k, names in lists.items():
        wins = [
            int(scores[a][k] > scores[b][k]) + int(scores[a][k] >= scores[b][k])
            for a in ups
            for b in downs
        ]
        out[k] = {
            "cities": names,
            "caught": len(ups.intersection(names)),
            "false": len(set(names) - ups),
            "pairs": len(wins),
            "auc": mean(wins) / 2 if wins else None,
        }
    return {"n": len(scores), "up": len(ups), "down": len(downs), "lists": out}


def focus(ws: list[dict]) -> dict:
    rows = [w for w in ws if any(c["pressure"] for c in w["cities"].values())]
    if [w["origin"][:7] for w in rows] != ["2025-07", "2025-12", "2026-03"]:
        raise ValueError("unexpected consecutive months")
    groups = {
        "all": (),
        "without_beijing": ("北京",),
        "outside_primary": tuple(TRAIN_CITIES),
    }
    cs = [c for w in rows for c in w["cities"].values() if c["pressure"]]
    return {
        "changes": {k: paired(cs, k, "X") for k in "BMN"},
        "watch": {
            name: {w["origin"]: watch(w["cities"], omit) for w in rows}
            for name, omit in groups.items()
        },
    }


def qualifies(rows: dict) -> bool:
    for t in ("2025-12-12", "2026-03-12"):
        r = rows[t]
        if not (r["up"] and r["down"]):
            return False
        for key in ("level", "mild"):
            if any(
                r["lists"]["change"][v] <= r["lists"][key][v] for v in ("caught", "auc")
            ):
                return False
    return True


def build() -> dict:
    _verified(SOURCE, SOURCE_SHA)
    reports, signals = sources()
    data = consecutive(signals)
    acquired = max(r["downloaded_at"] for r in reports)

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        if not w["origin"] <= w["issued_on"] < acquired[:10]:
            raise ValueError("review retrieval clock")
        table = data.get(w["origin"], {})
        cells = {}
        for city, c in w["cities"].items():
            delta, level = table.get(city, (None, None))
            cells[city] = {**decide(c["forecast_pct"], delta), "level": level}
        return cells

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_search_change", rule, focus)
    doc["code_sha256"][SOURCE.relative_to(ROOT).as_posix()] = SOURCE_SHA
    checks = {
        stage + "_" + name: qualifies(rows)
        for stage, g in doc["joint"].items()
        for name, rows in g["focus"]["watch"].items()
    }
    return {
        **doc,
        "pressure_reports": reports,
        "pressure_available_at": acquired,
        "catalog_sha256": CATALOG_SHA,
        "facts_sha256": FACTS_SHA,
        "review_checks": checks,
        "review_passed": all(checks.values()),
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
