"""Paired test of early resale asking-price and rental quotes."""

from __future__ import annotations

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from hashlib import sha256
from statistics import mean

from src.analysis.six_month.__main__ import ROOT, safe_output
from src.analysis.six_month.contracts import HOLDOUT_CITIES, add_months

from .city_calibration_panel import Calendar
from .city_direction import direction
from .city_dual_study import build as replay
from .city_dual_study import forecast
from .city_reversal_metrics import paired
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_ASKING_LEAD_PROTOCOL_20261213.md"
PROTOCOL_SHA = "eb798ad4bd382523fcb719ab31bb922befda4490185c735dba21bbc3417de57c"
CATALOG = ROOT / "docs/analysis/six-month/CITY_ASKING_LEAD_SOURCES_20261213.csv"
CATALOG_SHA = "752472b6d76c2b357b5aaf422aa582e1a2aa3af4d3c8f668a5924220230eb570"
FACTS = ROOT / "docs/analysis/six-month/CITY_ASKING_LEAD_FACTS_20261213.csv"
FACTS_SHA = "5f053392eefd76268fd54d3789ef70d0bda8b5cf24a80c18be331f8737a1230d"
ZONE = timezone(timedelta(hours=8))


def entry(r: dict) -> dict:
    code = r["code"]
    link = re.fullmatch(
        r"https://pdf\.dfcfw\.com/pdf/H3_"
        + re.escape(code)
        + r"_1\.pdf(?:\?(\d{13})\.pdf)?",
        r["pdf_url"],
    )
    if (
        not link
        or not re.fullmatch("AP[0-9]{18}", code)
        or not re.fullmatch("[a-f0-9]{64}", r["pdf_sha256"])
    ):
        raise ValueError("invalid bulletin identity")
    origin = add_months(date.fromisoformat(r["observation_month"] + "-01"), 1).replace(
        day=12
    )
    dates = [
        date.fromisoformat(r["modified"]),
        date(int(code[2:6]), int(code[6:8]), int(code[8:10])),
    ]
    if link[1]:
        dates.append(datetime.fromtimestamp(int(link[1]) // 1000, ZONE).date())
    status = "unknown"
    if r["listed"]:
        if not re.fullmatch(
            r"https://(?:www\.cih-index\.com/report|mreport\.cih-index\.com/cih)/detail/\d+\.html(?:\?agentcode=\d+)?",
            r["source_url"],
        ) or not re.fullmatch("[a-f0-9]{64}", r["source_sha256"]):
            raise ValueError("invalid directory")
        dates.append(date.fromisoformat(r["listed"]))
        status = "ok" if max(dates) < origin else "late"
    elif r["source_url"] or r["source_sha256"]:
        raise ValueError("missing directory date")
    acquired = datetime.fromisoformat(r["downloaded_at"])
    if (
        acquired.tzinfo != ZONE
        or max(dates) > acquired.date()
        or max(dates) < origin.replace(day=1)
        or r["status"] != status
    ):
        raise ValueError("inconsistent release clock")
    return {
        **r,
        "origin": str(origin),
        "public_by": str(max(dates)) if r["listed"] else None,
    }


def sources() -> tuple[list[dict], dict]:
    reports = [
        entry(r)
        for r in csv.DictReader(_verified(CATALOG, CATALOG_SHA).decode().splitlines())
    ]
    valid = {r["code"]: r["origin"] for r in reports if r["status"] == "ok"}
    if (
        len({r["origin"] for r in reports}) != 24
        or len({r["code"] for r in reports}) != len(reports)
        or len(reports) != 24
    ):
        raise ValueError("duplicate or missing issue")
    tables: dict[str, dict] = {t: {} for t in valid.values()}
    for r in csv.DictReader(_verified(FACTS, FACTS_SHA).decode().splitlines()):
        t = valid[r["code"]]
        city = r["city"]
        page = int(r["ask_page"])
        rent = int(r["rent_bp"]) if r["rent_bp"] else None
        ask = int(r["ask_bp"])
        if (
            city in HOLDOUT_CITIES
            or city in tables[t]
            or page not in (7, 8)
            or r["rent_page"] != ("" if rent is None else str(page + 2))
            or ask <= -10000
            or (rent is not None and rent <= -10000)
        ):
            raise ValueError("invalid price quote")
        tables[t][city] = (ask, rent)
    if len(valid) != 10 or any(
        len(v) != 37 or sum(y is not None for x, y in v.values()) != 28
        for v in tables.values()
    ):
        raise ValueError("incomplete quoted panel")
    return reports, tables


def decide(f: dict, quote: tuple[int, int | None] | None, latest: int) -> dict:
    ask, rent = quote if quote else (None, None)
    s = direction(f["B"])
    opposite = ask is not None and ask * s < 0
    return forecast(
        f,
        (
            opposite and rent is not None and rent * s < 0,
            opposite,
            opposite and latest * s < 0,
        ),
        ask_bp=ask,
        rent_bp=rent,
        official_bp=latest,
    )


def focus(ws: list[dict]) -> dict:
    rows = [w for w in ws if "2022-12-12" <= w["origin"] <= "2025-12-12"]

    def subset(block: list[dict]) -> dict:
        cells = [c for w in block for c in w["cities"].values()]

        def stats(cs: list[dict]) -> dict:
            return {
                "n": len(cs),
                "rises": sum(c["observed_sign"] > 0 for c in cs),
                "misses": sum(
                    c["forecast_sign"]["X"] < 0 < c["observed_sign"] for c in cs
                ),
                "changes": {k: paired(cs, k, "X") for k in "BMN"},
            }

        return {
            "all": stats(cells),
            "quoted": stats([c for c in cells if c["ask_bp"] is not None]),
            "both": stats([c for c in cells if c["rent_bp"] is not None]),
        }

    if len(rows) != 37 or rows[13]["origin"] != "2024-01-12":
        raise ValueError("changed time split")
    return {
        "all": subset(rows),
        "early": subset(rows[:13]),
        "later": subset(rows[13:]),
        "years": {
            str(y): subset([w for w in rows if w["origin"].startswith(str(y))])
            for y in range(2022, 2026)
        },
    }


def nowcast(proxy: dict) -> dict:
    pairs = []
    for panel in proxy.values():
        for w, u in zip(
            panel["initial"]["windows"], panel["revision"]["windows"], strict=True
        ):
            if w["origin"] != u["origin"] or not w["issued_on"] < u["issued_on"]:
                raise ValueError("misaligned releases")
            for k, c in w["cities"].items():
                if c["ask_bp"] is not None:
                    pairs.append(
                        (c["ask_bp"], c["official_bp"], u["cities"][k]["official_bp"])
                    )
    if len(pairs) != 370:
        raise ValueError("unexpected quote coverage")

    def stats(rows: list[tuple[int, int, int]]) -> dict:
        return {
            "n": len(rows),
            "always_down": sum(y < 0 for _, _, y in rows),
            **{
                key: {
                    "hits": sum(direction(r[i]) == direction(r[2]) for r in rows),
                    "mae_bp": mean(abs(r[i] - r[2]) for r in rows) if rows else None,
                }
                for i, key in enumerate(("ask", "carry"))
            },
        }

    return {
        "all": stats(pairs),
        **{
            str(s): stats([r for r in pairs if direction(r[2]) == s])
            for s in (-1, 0, 1)
        },
    }


def build() -> dict:
    reports, tables = sources()
    acquired = max(r["downloaded_at"] for r in reports)

    def rule(cal: Calendar, w: dict, _unused: dict) -> dict:
        t = w["origin"]
        m = date.fromisoformat(w["reference_month"] + "-01")
        if (
            not t <= w["issued_on"] < acquired[:10]
            or str(cal[m][0]) > w["issued_on"]
            or m
            != add_months(
                date.fromisoformat(t).replace(day=1), -2 if t == w["issued_on"] else -1
            )
        ):
            raise ValueError("review official clock")
        return {
            city: decide(
                c["forecast_pct"],
                tables.get(t, {}).get(city),
                round((cal[m][1][city] - 100) * 100),
            )
            for city, c in w["cities"].items()
        }

    doc = replay(PROTOCOL, PROTOCOL_SHA, "run_city_asking_lead", rule, focus)
    for result in doc["joint"].values():
        block = result["focus"]["all"]
        if block["quoted"]["n"] != 370 or block["both"]["n"] != 280:
            raise ValueError("unknown quote city")
    checks = doc["checks"]
    for period in ("early", "later"):
        checks[period] = (
            doc["joint"]["initial"]["focus"][period]["all"]["changes"]["B"]["net"] > 0
        )
    return {
        **doc,
        "passed": all(checks.values()),
        "reports": reports,
        "quotes_available_at": acquired,
        "catalog_sha256": CATALOG_SHA,
        "facts_sha256": FACTS_SHA,
        "nowcast": nowcast(doc["publication_proxy"]),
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
