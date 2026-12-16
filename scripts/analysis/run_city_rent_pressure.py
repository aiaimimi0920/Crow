"""Paired test of rental supply, demand, asking rents and resale volumes."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, TRAIN_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_contract_transfer import observations
from .run_city_contract_transfer import signals as contracts
from .run_city_regime import _verified
from .run_city_search_pressure import focus as pressure_focus

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_RENT_PRESSURE_PROTOCOL_20261213.md"
PROTOCOL_SHA = "04aab671f36baeae0370ba59f9b6d9d43e192cc7eb67e46d3b8f08269d410e88"
CATALOG = ROOT / "docs/analysis/six-month/CITY_RENT_PRESSURE_SOURCES_20261213.csv"
CATALOG_SHA = "fa6e35cc5a3a1972c8b137d3e5fb491583362db6800c5c9f0665076677d0591d"
FACTS = ROOT / "docs/analysis/six-month/CITY_RENT_PRESSURE_FACTS_20261213.csv"
FACTS_SHA = "c50134bce52e17bc7a1ecbe7c669ecc25d6d6299c52105ca671cbbdab45124ae"
ZONE = timezone(timedelta(hours=8))


TRANSFER = OUTPUT_ROOT / "city-contract-transfer-20261213-v1.json"
TRANSFER_SHA = "08fccc330db30058fcbdd9cc0b3314355c7526043dbe46325ffce12ef778d156"
FOCUS = "scripts/analysis/run_city_search_pressure.py"
FOCUS_SHA = "db53bfe4ca1bb055b4b0168e5edcb8812c869f5228fce18b8e1202e7bb653e43"


def entry(r: dict) -> dict:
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
    ):
        raise ValueError("invalid bulletin identity")
    month = date.fromisoformat(r["observation_month"] + "-01")
    origin = add_months(month, 1).replace(day=12)
    link_day = datetime.fromtimestamp(int(link[1]) // 1000, ZONE).date()
    latest = max(
        link_day,
        date.fromisoformat(r["modified"]),
        date.fromisoformat(r["listed"]),
        date.fromisoformat(r["created"]) if r["created"] else date.min,
    )
    acquired = datetime.fromisoformat(r["downloaded_at"])
    if (
        r["listed"][:7] != str(origin)[:7]
        or acquired.tzinfo != ZONE
        or latest > acquired.date()
        or (r["pages"], r["status"])
        not in {
            ("18", "legacy"),
            ("15", "half"),
            ("13", "ok"),
            ("13", "duplicate"),
            ("13", "late"),
        }
        or (r["pages"] == "13" and (latest >= origin) != (r["status"] == "late"))
    ):
        raise ValueError("inconsistent release clock")
    return {
        **r,
        "origin": str(origin),
        "link_day": str(link_day),
        "public_by": str(latest),
    }


def ranks(values: dict[str, tuple[int, int]]) -> dict:
    n = len(values)
    if n != 23:
        raise ValueError("incomplete rental panel")
    out = {}
    for city, (g, l) in values.items():

        def count(i: int, x: int, city: str = city) -> int:
            return sum(
                int(x > v[i]) + int(x >= v[i]) for k, v in values.items() if k != city
            )

        out[city] = {
            "g_bp": g,
            "l_bp": l,
            "g_votes": count(0, g),
            "l_votes": count(1, l),
            "possible": 2 * (n - 1),
        }
    return out


def sources() -> tuple[list[dict], dict]:
    reports = [
        entry(r)
        for r in csv.DictReader(_verified(CATALOG, CATALOG_SHA).decode().splitlines())
    ]
    valid = {r["code"]: r for r in reports if r["status"] == "ok"}
    if len({r["origin"] for r in valid.values()}) != len(valid) or len(
        {r["code"] for r in reports}
    ) != len(reports):
        raise ValueError("duplicate bulletin")
    for r in reports:
        if r["status"] == "duplicate" and not any(
            v["origin"] == r["origin"] and v["public_by"] < r["public_by"]
            for v in valid.values()
        ):
            raise ValueError("missing first edition")
    tables: dict[str, dict] = {code: {} for code in valid}
    for r in csv.DictReader(_verified(FACTS, FACTS_SHA).decode().splitlines()):
        code, city = r["code"], r["city"]
        if code not in valid or city in HOLDOUT_CITIES or city in tables[code]:
            raise ValueError("unexpected city or bulletin")
        pages = [int(r[k + "_page"]) for k in ("rent", "stock", "heat")]
        rent, stock, heat = [int(r[k + "_bp"]) for k in ("rent", "stock", "heat")]
        if (
            not 0 < pages[0] < pages[1] <= pages[2] <= int(valid[code]["pages"])
            or min(stock, heat, rent) < -10000
        ):
            raise ValueError("invalid page or monthly change")
        tables[code][city] = (heat - stock, rent)
    if len(valid) != 5 or len({frozenset(v) for v in tables.values()}) != 1:
        raise ValueError("incomplete locked panel")
    return reports, {valid[k]["origin"]: ranks(v) for k, v in tables.items()}


def decide(f: dict, r: dict | None, q: dict | None) -> dict:
    x = f["B"]
    eligible = direction(x) < 0 and x == f["Z"] == f["D"]
    gain = eligible and q is not None and q["normalized"]
    confirm = eligible and r is not None and min(r["g_bp"], r["l_bp"]) > 0
    above = r is not None and 2 * min(r["g_votes"], r["l_votes"]) > r["possible"]
    return forecast(
        f,
        (confirm and above, confirm, confirm and gain),
        pressure=r,
        quantity=q,
        volume_pct=-x / 2 if gain else x,
    )


def audit(cells: list[dict]) -> dict:
    groups: dict[str, list[dict]] = {"missing": [], "rejected": [], "confirmed": []}
    for c in cells:
        if c["volume_pct"] == c["forecast_pct"]["X"]:
            continue
        key = (
            "missing"
            if c["pressure"] is None
            else ("confirmed" if c["forecast_sign"]["N"] > 0 else "rejected")
        )
        groups[key].append(
            {
                **c,
                "forecast_sign": {
                    **c["forecast_sign"],
                    "V": direction(c["volume_pct"]),
                },
                "forecast_pct": {**c["forecast_pct"], "V": c["volume_pct"]},
            }
        )
    return {k: paired(v, "V", "X") for k, v in groups.items()}


def focus(ws: list[dict]) -> dict:
    rows = ws[-16:]
    other = [c for w in rows for k, c in w["cities"].items() if k not in TRAIN_CITIES]
    return {
        **pressure_focus(ws),
        "without_primary": paired(other, "B", "X"),
        "volume": {k: audit([w["cities"][k] for w in rows]) for k in ("北京", "深圳")},
    }


def build() -> dict:
    reports, signals = sources()
    acquired = max(r["downloaded_at"] for r in reports)
    prior = json.loads(_verified(TRANSFER, TRANSFER_SHA))
    code = {**prior["code_sha256"], FOCUS: FOCUS_SHA}
    for path, h in code.items():
        _verified(ROOT / path, h)
    data = observations()

    def rule(_cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        if not t <= w["issued_on"] < acquired[:10]:
            raise ValueError("review retrieval clock")
        table = signals.get(t, {})
        volume = contracts(data, t) if "2025-01-12" <= t <= "2026-04-12" else {}
        return {
            city: decide(c["forecast_pct"], table.get(city), volume.get(city))
            for city, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_rent_pressure", rule, focus)
    doc["code_sha256"].update(code)
    doc["inputs"][TRANSFER.name] = TRANSFER_SHA
    for stage, result in doc["joint"].items():
        if result["focus"]["all"]["eligible"] != sum(map(len, signals.values())):
            raise ValueError("unexpected city or date")
        for panel, p in doc["publication_proxy"].items():
            old = prior["publication_proxy"][panel][stage]["windows"][-16:]
            for w, u in zip(p[stage]["windows"][-16:], old, strict=True):
                if w["origin"] != u["origin"] or any(
                    c["volume_pct"] != u["cities"][k]["forecast_pct"]["B"]
                    for k, c in w["cities"].items()
                ):
                    raise ValueError("changed volume rule")
    f = doc["joint"]["initial"]["focus"]
    checks = doc["checks"]
    for k in ("without_beijing", "before_december"):
        checks[k] = f[k]["changes"]["B"]["net"] > 0
    checks["without_primary"] = f["without_primary"]["net"] > 0
    checks["without_best_net"] = f["without_best_net"]["B"] > 0
    return {
        **doc,
        "passed": all(checks.values()),
        "rent_reports": reports,
        "rent_available_at": acquired,
        "catalog_sha256": CATALOG_SHA,
        "facts_sha256": FACTS_SHA,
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
