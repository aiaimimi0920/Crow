"""As-published broker activity and sales estimates, separated from later actuals."""

from __future__ import annotations

import argparse
import csv
import json
import re
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from math import prod
from statistics import mean

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_projection_surprise import ranking
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_AGENCY_PULSE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "fc5045f377a99e3edc588233677c9885c76ec72d1e432b940d881afa35c7439c"
CATALOG = ROOT / "docs/analysis/six-month/CITY_AGENCY_PULSE_SOURCES_20261213.csv"
CATALOG_SHA = "aca71832718857b29bf1c035ca9c0d3a71e8a737fa31d28c94a33e01b85fe929"
FACTS = ROOT / "docs/analysis/six-month/CITY_AGENCY_PULSE_FACTS_20261213.csv"
FACTS_SHA = "8acd6d22235378e53d6840f0135e81279c541f400922a90a2d6a367786f6c4de"
RANK_FILE = "scripts/analysis/run_city_projection_surprise.py"
RANK_SHA = "be6f0109f524fad1258a5a20e8601f031221395efb95558f6e6c30660549c560"
ZONE = timezone(timedelta(hours=8))


def entry(r: dict, seen: set[tuple[str, str]]) -> dict:
    code = r["code"]
    link = re.fullmatch(
        r"https://pdf\.dfcfw\.com/pdf/H3_"
        + re.escape(code)
        + r"_1\.pdf\?(\d{13})\.pdf",
        r["url"],
    )
    if (
        not link
        or not re.fullmatch("AP[0-9]{18}", code)
        or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
        or r["kind"] not in ("broker", "sale")
        or r["listed"] != str(date.fromisoformat(code[2:10]))
    ):
        raise ValueError("invalid bulletin identity")
    origin = add_months(date.fromisoformat(r["observation_month"] + "-01"), 1).replace(
        day=12
    )
    dates = [
        date.fromisoformat(r["listed"]),
        date.fromisoformat(r["modified"]),
        datetime.fromtimestamp(int(link[1]) // 1000, ZONE).date(),
    ]
    if r["created"]:
        dates.append(date.fromisoformat(r["created"]))
    acquired = datetime.fromisoformat(r["downloaded_at"])
    key = (r["kind"], str(origin))
    status = (
        "late"
        if max(dates) >= origin
        else "legacy"
        if not r["page"]
        else "duplicate"
        if key in seen
        else "ok"
    )
    if (
        acquired.tzinfo != ZONE
        or max(dates) > acquired.date()
        or dates[0] < origin.replace(day=1)
        or status != r["status"]
        or (r["page"] and not 1 <= int(r["page"]) <= int(r["pages"]))
    ):
        raise ValueError("inconsistent release clock")
    if status == "ok":
        seen.add(key)
    return {**r, "origin": str(origin), "public_by": str(max(dates))}


def days(m: date) -> int:
    return monthrange(m.year, m.month)[1]


def sources() -> tuple[list[dict], dict, dict]:
    seen: set[tuple[str, str]] = set()
    reports = [
        entry(r, seen)
        for r in csv.DictReader(_verified(CATALOG, CATALOG_SHA).decode().splitlines())
    ]
    by_code = {r["code"]: r for r in reports}
    if len(reports) != 26 or len(by_code) != 26 or len(seen) != 11:
        raise ValueError("duplicate or missing issue")
    tables: dict[str, dict] = {}
    actuals: dict[tuple[date, str], tuple[str, int, str]] = {}
    positions: set[tuple[str, str, int]] = set()
    for row in csv.DictReader(_verified(FACTS, FACTS_SHA).decode().splitlines()):
        code, city, side, j = row["code"], row["city"], row["side"], int(row["row"])
        r = by_code[code]
        t = r["origin"]
        m = date.fromisoformat(r["observation_month"] + "-01")
        prev = add_months(m, -1)
        key = (code, side, j)
        if not city or city in HOLDOUT_CITIES or key in positions or not r["page"]:
            raise ValueError("invalid source position")
        positions.add(key)
        index, a, b, y = [
            int(row[h]) if row[h] else None
            for h in ("index_x100", "actual_tm3", "actual_tm2", "estimate_tm1")
        ]
        if r["kind"] == "broker":
            if (
                r["status"] != "ok"
                or side not in ("L", "R")
                or not 1 <= j <= 23
                or index is None
                or not 0 <= index <= 10000
                or (a, b, y) != (None, None, None)
            ):
                raise ValueError("invalid broker index")
            info: dict[str, float] = {"index": index}
        else:
            if (
                side != "C"
                or not 1 <= j <= 35
                or index is not None
                or b is None
                or b <= 0
                or (a is not None) != (m.year == 2026)
                or (a is not None and a <= 0)
                or (y is None) != (r["status"] == "late")
                or (y is not None and y <= 0)
            ):
                raise ValueError("invalid sales columns")
            for month, value in ((add_months(m, -2), a), (prev, b)):
                if value is not None:
                    rec = (r["public_by"], value, code)
                    existing = actuals.get((month, city))
                    if existing and existing[1] != value:
                        raise ValueError("revised actuals require review")
                    actuals[month, city] = min(rec, existing) if existing else rec
            if y is None:
                continue
            info = {
                "previous": b,
                "estimate": y,
                "ratio": y * days(prev) / (b * days(m)),
            }
        cell = tables.setdefault(t, {}).setdefault(city, {})
        if cell.keys() & info.keys():
            raise ValueError("duplicate city")
        cell.update(info)
    for kind, t in seen:
        if sum(
            ("index" if kind == "broker" else "estimate") in c
            for c in tables[t].values()
        ) != (24 if kind == "broker" else 17):
            raise ValueError("incomplete panel")
    return reports, tables, actuals


def audit(tables: dict, actuals: dict) -> dict:
    pairs = []
    for t, rows in tables.items():
        m = add_months(date.fromisoformat(t).replace(day=1), -1)
        scale = days(m) / days(add_months(m, -1))
        for city, c in rows.items():
            if "estimate" not in c or (m, city) not in actuals:
                continue
            public, y, code = actuals[m, city]
            if public <= t:
                raise ValueError("unexpected actuals clock")
            b = c["previous"]
            pairs.append(
                {
                    "city": city,
                    "origin": t,
                    "later_report": code,
                    "actual": y,
                    "estimate": c["estimate"],
                    "carry": b,
                    "daily": b * scale,
                }
            )

    def summary(rows: list[dict]) -> dict:
        return {
            "n": len(rows),
            **{
                h: {
                    "hits": sum(
                        direction(r[h] - r["carry"])
                        == direction(r["actual"] - r["carry"])
                        for r in rows
                    ),
                    "mae": mean(abs(r[h] - r["actual"]) for r in rows),
                }
                for h in ("estimate", "carry", "daily")
            },
        }

    return {
        "pairs": pairs,
        "all": summary(pairs),
        "months": {
            t: summary([r for r in pairs if r["origin"] == t])
            for t in sorted({r["origin"] for r in pairs})
        },
    }


def decide(f: dict, data: dict, trailing: float | None) -> dict:
    down = direction(f["B"]) < 0
    hot = down and data.get("index", 0) > 5000
    active = down and data.get("ratio", 0) > 1
    return forecast(f, (hot and active, hot, active), pulse=data, trailing=trailing)


def midranks(values: list[float]) -> list[int]:
    return [sum(direction(x - y) for y in values) for x in values]


def alerts(ws: list[dict], fields: tuple[str, ...], omit: tuple[str, ...]) -> dict:
    stats: dict[str, list] = {k: [] for k in ("signal", "shallow", "trailing")}
    covered = missed = budget = 0
    for w in ws:
        cells = [
            c
            for k, c in w["cities"].items()
            if k not in omit and all(h in c["pulse"] for h in fields)
        ]
        covered += len(cells)
        pool = [c for c in cells if c["forecast_sign"]["X"] < 0]
        if not pool:
            continue
        actual = [c["observed_sign"] > 0 for c in pool]
        missed += sum(actual)
        budget += min(5, len(pool))
        cols = [[c["pulse"][h] for c in pool] for h in fields]
        signal = (
            cols[0]
            if len(cols) == 1
            else [sum(z) for z in zip(*map(midranks, cols), strict=True)]
        )
        for name, values in zip(
            stats,
            (
                signal,
                [c["forecast_pct"]["X"] for c in pool],
                [c["trailing"] for c in pool],
            ),
            strict=True,
        ):
            stats[name].append(ranking(values, actual))
    ranks = {}
    for name, events in stats.items():
        hits = sum(x for x, _, _ in events)
        auc = [z / y for _, y, z in events if y]
        ranks[name] = {
            "hits": hits,
            "false": budget - hits,
            "paired_months": len(auc),
            "auc": mean(auc) if auc else None,
        }
    return {"covered": covered, "missed": missed, "budget": budget, "ranks": ranks}


def focus(ws: list[dict]) -> dict:
    def subset(block: list[dict], omit: tuple[str, ...] = ()) -> dict:
        cs = [c for w in block for k, c in w["cities"].items() if k not in omit]
        return {
            "changes": {k: paired(cs, k, "X") for k in "BMN"},
            "alerts": {
                kind: alerts(block, fields, omit)
                for kind, fields in (
                    ("broker", ("index",)),
                    ("sales", ("ratio",)),
                    ("both", ("index", "ratio")),
                )
            },
        }

    recent = [w for w in ws if w["origin"] >= "2025-01"]
    return {
        "all": subset(recent),
        "excluding": subset(recent, ("北京", "深圳")),
        **{
            y: subset([w for w in recent if w["origin"].startswith(y)])
            for y in ("2025", "2026")
        },
    }


def build() -> dict:
    _verified(ROOT / RANK_FILE, RANK_SHA)
    reports, tables, actuals = sources()
    acquired = max(r["downloaded_at"] for r in reports)

    def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        table = tables.get(t, {})
        m = date.fromisoformat(w["reference_month"] + "-01")
        history = [add_months(m, j) for j in (-2, -1, 0)]
        if (
            not t <= w["issued_on"] < acquired[:10]
            or m
            != add_months(
                date.fromisoformat(t).replace(day=1), -2 if t == w["issued_on"] else -1
            )
            or (table and any(str(cal[j][0]) > w["issued_on"] for j in history))
        ):
            raise ValueError("review official clock")
        return {
            k: decide(
                c["forecast_pct"],
                table.get(k, {}),
                prod(cal[j][1][k] / 100 for j in history) if k in table else None,
            )
            for k, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_agency_pulse", rule, focus)
    doc["code_sha256"][RANK_FILE] = RANK_SHA
    checks = doc["checks"]
    for year in ("2025", "2026"):
        checks[year] = doc["joint"]["initial"]["focus"][year]["changes"]["B"]["net"] > 0
    for group in doc["joint"].values():
        if [a["covered"] for a in group["focus"]["all"]["alerts"].values()] != [
            144,
            85,
            51,
        ]:
            raise ValueError("unmatched city")
    passed = {
        key: all(
            r["signal"]["hits"]
            > max(r["shallow"]["hits"], r["trailing"]["hits"]) + 1e-10
            for g in doc["joint"].values()
            for year in ("2025", "2026")
            for r in [g["focus"][year]["alerts"][key]["ranks"]]
        )
        for key in ("broker", "sales", "both")
    }
    return {
        **doc,
        "passed": all(checks.values()),
        "reports": reports,
        "pulse_available_at": acquired,
        "alert_passed": passed,
        "catalog_sha256": CATALOG_SHA,
        "facts_sha256": FACTS_SHA,
        "volume_audit": audit(tables, actuals),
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
