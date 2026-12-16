"""Check whether Beijing's 2014 recovery was visible before the frozen price calls."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import date
from hashlib import sha256
from io import StringIO
from pathlib import Path
from urllib.parse import urlsplit

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_beijing_season import VARIANTS, decide, evidence
from .city_beijing_volume import CHECKED, CITY, FIELDS, Calendar, Report
from .city_breadth_trend import DATES
from .city_direction_metrics import scores
from .city_five_panels import load_inputs
from .city_reversal_metrics import paired
from .city_turn_gate import score
from .run_city_beijing_season import DOCS, PARENT
from .run_city_regime import _verified

PROTOCOL = DOCS / "CITY_BEIJING_RECOVERY_PROTOCOL_20261213.md"
PROTOCOL_SHA = "e25bba44461088debb075822260047061debbc7cfd31eaf4592748091428e9a5"
SOURCES = DOCS / "CITY_BEIJING_RECOVERY_SOURCES_20261213.csv"
SOURCES_SHA = "aa037c0c1afa25da3ae2cb75299ae7e7688379475b3d72d5b107062ff58b2217"
LEDGER = OUTPUT_ROOT / "city-beijing-season-20261213-v1.json"
LEDGER_SHA = "2011215c46f9291811b0c2f7b3799e4b1f3caf1d30c7c1aed79c321dd4587504"
START = date(2014, 12, 12)
KEYS = "QBTSM"


def calendar(raw: bytes, variant: str, *, actual: bool) -> Calendar:
    reader = csv.reader(StringIO(raw.decode("utf-8")), strict=True)
    if next(reader, None) != FIELDS or variant not in VARIANTS[1:]:
        raise ValueError("invalid historical supplement")
    cal: Calendar = {}
    seen = set()
    expected = {add_months(date(y, 9, 1), i) for y in (2013, 2014) for i in range(8)}
    for period, stamp, units, tier, url in reader:
        m = date.fromisoformat(period + "-01")
        d = date.fromisoformat(stamp)
        address = urlsplit(url)
        if (
            m not in expected
            or not add_months(m, 1) <= d < add_months(m, 4)
            or str(d) != stamp
            or tier not in VARIANTS[1:]
            or (m, url) in seen
            or not units.isascii()
            or not units.isdecimal()
            or units.startswith("0")
            or address.scheme not in ("http", "https")
            or not address.hostname
            or address.username is not None
        ):
            raise ValueError("invalid recovery citation")
        seen.add((m, url))
        if VARIANTS.index(tier) <= VARIANTS.index(variant):
            cal.setdefault(m, []).append(
                Report(CHECKED if actual else d, int(units), tier, url)
            )
    if {m for m, _ in seen} != expected:
        raise ValueError("incomplete recovery calendar")
    return cal


def project(cal: Calendar, w: dict) -> dict:
    at = date.fromisoformat(w["issued_on"])
    info = evidence(cal, at)
    # The absolute turnover thresholds were published only in 2020.
    del info["level"]
    cells = {}
    for name, c in w["cities"].items():
        local = {**info, "level": 0} if name == CITY else {}
        call = decide(c["forecast_pct"], local, c["speed"])
        cells[name] = {k: {j: v[j] for j in KEYS} for k, v in call.items()}
    split = at.month in (2, 5)
    return {
        **{k: w[k] for k in DATES},
        "volume": info,
        "split_holiday": split,
        "speed": w["cities"][CITY]["speed"],
        "cities": cells,
    }


def metrics(cs: list[dict]) -> dict:
    return {
        "scores": {k: scores(cs, k) for k in KEYS},
        "deltas": {k: paired(cs, k, "Q") for k in KEYS[1:]},
    }


def summarize(rows: list[dict]) -> dict:
    first = {
        k: next(
            (w["issued_on"] for w in rows if w["cities"][CITY]["forecast_sign"][k] > 0),
            None,
        )
        for k in KEYS
    }
    first["volume"] = next(
        (w["issued_on"] for w in rows if w["volume"]["vote"] > 0), None
    )
    return {
        "windows": rows,
        "first_up": first,
        "beijing": metrics([w["cities"][CITY] for w in rows]),
        "four": metrics([c for w in rows for c in w["cities"].values()]),
    }


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    raw = _verified(SOURCES, SOURCES_SHA)
    old = json.loads(_verified(LEDGER, LEDGER_SHA))
    code = old["code_sha256"].copy()
    for path, digest in code.items():
        _verified(ROOT / path, digest)
    for path, digest in old["inputs"].items():
        _verified(OUTPUT_ROOT / path, digest)
    code["scripts/analysis/run_city_beijing_recovery.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    panels = json.loads(_verified(PARENT, old["inputs"][PARENT.name]))[
        "publication_proxy"
    ]["primary"]
    meta, _, prices, _, _ = load_inputs()
    if meta["retrieval"]["primary"] != old["retrieval"]:
        raise ValueError("review actual clock")
    actual = calendar(raw, "stress", actual=True)
    variants: dict[str, dict] = {v: {} for v in VARIANTS[1:]}
    origins = [str(add_months(START, i)) for i in range(6)]
    for stage, batch in panels.items():
        windows = [w for w in batch["windows"] if w["origin"] in origins]
        if [w["origin"] for w in windows] != origins or any(
            project(actual, w)["volume"]["ranges"] for w in windows
        ):
            raise ValueError("wrong recovery period or actual availability")
        for version, groups in variants.items():
            cal = calendar(raw, version, actual=False)
            calls = [project(cal, w) for w in windows]
            rows = [
                score(prices["primary"], c, w)
                for c, w in zip(calls, windows, strict=True)
            ]
            groups[stage] = summarize(rows)
    return {
        "kind": "beijing_recovery_timing_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**old["inputs"], LEDGER.name: LEDGER_SHA},
        "code_sha256": code,
        "citations": {SOURCES.name: SOURCES_SHA},
        "verified_forecast_accuracy": None,
        "historical_vintage_verified": False,
        "retrieval": old["retrieval"],
        "first_retrieval": {**old["first_retrieval"], "recovery": str(CHECKED)},
        "publication_proxy": variants,
        "diagnostic_only": True,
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
