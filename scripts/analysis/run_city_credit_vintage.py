"""Post-hoc attachment-date sensitivity, never backdating actual retrieval."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_barometer import calendars
from .city_beijing_credit import Series, evaluate
from .city_beijing_credit_source import HOST, LEGACY, PROTOCOL, PROTOCOL_SHA
from .city_credit import schedule
from .city_wuhan_demand import releases
from .market_release_2026 import BEIJING
from .run_city_beijing_credit import LOCAL
from .run_city_credit import CREDIT
from .run_city_exposure import FILES
from .run_city_horizon_weight import price_calendar
from .run_city_regime import _verified
from .run_city_turn_gate import DATA, REGIONAL

AS_OF = date(2026, 12, 13)
LEDGER = OUTPUT_ROOT / "city-beijing-credit-20261213-v1.json"
BEIJING_SHA = "535789855a3eda7273d0b4dd592ab2c028e0a204c5e3082a37c38a5c9e74c013"


def filename_day(row: dict) -> date | None:
    link = urlsplit(row["attachment_url"])
    if (
        link.scheme != "https"
        or link.netloc != urlsplit(HOST).netloc
        or link.query
        or link.fragment
    ):
        raise ValueError("unexpected Beijing attachment")
    if link.path.startswith(LEGACY) and row["observation_month"] < "2015-07":
        return None
    match = re.fullmatch(r"([0-9]{17})[0-9]{2}[.]xlsx?", Path(link.path).name)
    if not match:
        raise ValueError("unrecognized Beijing filename clock")
    stamp = datetime.strptime(match[1], "%Y%m%d%H%M%S%f").replace(tzinfo=BEIJING).date()
    if stamp > date.fromisoformat(row["input_available_at"][:10]):
        raise ValueError("filename after retrieval")
    return stamp


def delay(series: Series) -> tuple[Series, list[dict]]:
    out = {}
    changes = []
    for month, (published, row) in series.items():
        stamp = filename_day(row)
        day = max(published, stamp) if stamp else published
        if day > published:
            changes.append(
                {
                    "month": str(month)[:7],
                    "article": str(published),
                    "filename": str(day),
                }
            )
        out[month] = day, row
    return out, changes


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    parent = json.loads(_verified(LEDGER, BEIJING_SHA))
    code = parent["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    code["scripts/analysis/run_city_credit_vintage.py"] = sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    docs = {}
    wanted = {p.name for p in (DATA, REGIONAL, FILES["primary"], CREDIT, LOCAL)}
    for name, digest in parent["inputs"].items():
        raw = _verified(OUTPUT_ROOT / name, digest)
        if name in wanted:
            docs[name] = json.loads(raw)["sources"]
    prices = price_calendar("primary", docs[FILES["primary"].name])
    ref, _ = calendars(docs[DATA.name], docs[REGIONAL.name])
    national = schedule(docs[CREDIT.name], AS_OF, "publication_proxy")
    loans, changes = delay(releases(docs[LOCAL.name], "publication_proxy", AS_OF))
    proxy = {}
    for stage, group in parent["publication_proxy"].items():
        prior = {**group["primary"], "windows": group["windows"]}
        replay = evaluate(prices, ref, loans, national, stage, prior)
        for before, after in zip(group["windows"], replay["windows"], strict=True):
            if (
                after["signal"]["state"] == "ready"
                and after["cities"] != before["cities"]
            ):
                raise ValueError("delayed data introduced a different prediction")
        proxy[stage] = replay
    return {
        "kind": "beijing_attachment_sensitivity_v1",
        "post_hoc": True,
        "inputs": {**parent["inputs"], LEDGER.name: BEIJING_SHA},
        "code_sha256": code,
        "numpy_version": np.__version__,
        "seed": parent["seed"],
        "draws": parent["draws"],
        "basket": parent["basket"],
        "first_retrieval": parent["first_retrieval"],
        "retrieval": parent["retrieval"],
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "delayed": changes,
        "publication_proxy": proxy,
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
