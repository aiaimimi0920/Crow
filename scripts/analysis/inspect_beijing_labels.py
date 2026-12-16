"""Inspect a public resale release without promoting it to Crow curated input."""

import argparse
import csv
import io
import json
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from math import isfinite
from pathlib import Path
from statistics import median
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[2]
RELEASE_SHA256 = "01c281215ecefec9396578d28c6d5c5d2c9cae5fc717e5f3afcb514afd7e6eb3"
CSV_SHA256 = "34767df2c1174d60d133859fd8f93bb166f73b9d668654813b9f5a19a37dfd25"
SOURCE = "https://www.kaggle.com/datasets/ruiqurm/lianjia"
REQUIRED = {
    "url",
    "id",
    "Cid",
    "tradeTime",
    "price",
    "square",
    "district",
    "totalPrice",
}


@dataclass(frozen=True)
class PublicSale:
    """Source event and community keys, not verified physical property identities."""

    event_id: str
    community_id: str
    district_code: str
    traded_at: date
    unit_price: float
    area: float


def parse_sale(raw: dict) -> PublicSale:
    event, community = raw["id"].strip(), raw["Cid"].strip()
    if not re.fullmatch(r"[A-Za-z0-9]+", event) or not re.fullmatch(
        r"[0-9]+", community
    ):
        raise ValueError("invalid source identity")
    url = urlparse(raw["url"])
    if (
        url.scheme not in ("http", "https")
        or url.hostname != "bj.lianjia.com"
        or url.path != f"/chengjiao/{event}.html"
    ):
        raise ValueError("source URL and event identity disagree")
    district = raw["district"].strip()
    if district not in {str(i) for i in range(1, 14)}:
        raise ValueError("invalid source district code")
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw["tradeTime"]):
        raise ValueError("invalid trade date")
    try:
        traded = date.fromisoformat(raw["tradeTime"])
    except ValueError as exc:
        raise ValueError("invalid trade date") from exc
    if traded > date(2018, 7, 7):
        raise ValueError("trade after release date")
    try:
        price, area = float(raw["price"]), float(raw["square"])
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid price or area") from exc
    if not all(isfinite(v) and v > 0 for v in (price, area)):
        raise ValueError("invalid price or area")
    return PublicSale(event, community, district, traded, price, area)


def inspect_rows(rows, fields) -> tuple[list[PublicSale], dict]:
    if fields is None or not REQUIRED.issubset(fields):
        raise ValueError("required source columns missing")
    counts, rejected, seen = Counter(), Counter(), Counter()
    by_id, conflicts, districts, ratios = {}, set(), defaultdict(set), []
    for raw in rows:
        counts["raw_rows"] += 1
        if None in raw or any(raw.get(k) is None for k in REQUIRED):
            rejected["malformed CSV row"] += 1
            continue
        seen[raw["id"].strip()] += 1
        try:
            sale = parse_sale(raw)
        except ValueError as exc:
            rejected[str(exc)] += 1
            continue
        counts["valid_rows_before_event_dedup"] += 1
        if sale.event_id in by_id and by_id[sale.event_id] != sale:
            conflicts.add(sale.event_id)
        by_id[sale.event_id] = sale
        districts[sale.community_id].add(sale.district_code)
        try:
            ratio = float(raw["totalPrice"]) * 10000 / (sale.unit_price * sale.area)
        except (ValueError, TypeError, ZeroDivisionError):
            counts["price_ratio_unavailable"] += 1
        else:
            if isfinite(ratio) and ratio > 0:
                ratios.append(ratio)
                counts["price_ratio_outside_five_percent"] += abs(ratio - 1) > 0.05
            else:
                counts["price_ratio_unavailable"] += 1
    ambiguous = {key for key, values in districts.items() if len(values) != 1}
    eligible = [
        sale
        for key, sale in by_id.items()
        if key not in conflicts and sale.community_id not in ambiguous
    ]
    eligible.sort(key=lambda sale: (sale.traded_at, sale.event_id))
    months = Counter(sale.traded_at.strftime("%Y-%m") for sale in eligible)
    return eligible, {
        "status": "source_schema_inspected_not_strict_model_ready",
        "counts": dict(counts),
        "rejected_rows": dict(rejected),
        "source_event_ids": len(seen),
        "repeated_source_event_ids": sum(n > 1 for n in seen.values()),
        "extra_source_event_occurrences": sum(n - 1 for n in seen.values()),
        "conflicting_valid_event_ids": len(conflicts),
        "valid_unique_event_ids": len(by_id),
        "valid_extra_event_occurrences": counts["valid_rows_before_event_dedup"]
        - len(by_id),
        "source_community_ids_before_ambiguity_filter": len(districts),
        "community_ids_with_multiple_district_codes": len(ambiguous),
        "nonconflicting_events_excluded_for_ambiguous_community": sum(
            key not in conflicts and sale.community_id in ambiguous
            for key, sale in by_id.items()
        ),
        "source_schema_eligible_rows": len(eligible),
        "source_schema_eligible_communities": len({s.community_id for s in eligible}),
        "rows_by_month": dict(sorted(months.items())),
        "first_trade_date": str(eligible[0].traded_at) if eligible else None,
        "last_trade_date": str(eligible[-1].traded_at) if eligible else None,
        "price_unit_diagnostic": {
            "median_totalPrice_times_10000_div_price_area": median(ratios)
            if ratios
            else None,
            "interpretation": "Consistency diagnostic, not independent currency-unit certification; no filtering or conversion of source price.",
        },
        "strict_gate": {
            "admitted_rows": 0,
            "historical_availability_verified": False,
            "physical_asset_identity_verified": False,
            "crow_community_mapping_verified": False,
        },
        "limitations": [
            "Source declares completed ordinary resale; independent settlement verification not performed.",
            "Source community/district keys do not constitute a reviewed Crow cross-source mapping.",
            "Event-ID deduplication is not physical-property deduplication.",
            "Trade date is not historical publication/availability date.",
            "CC BY-NC-SA 4.0 is not unrestricted commercial-use permission.",
            "No model fit, final holdout or real accuracy acceptance is performed.",
        ],
    }


def inspect_release(path: Path) -> tuple[list[PublicSale], dict]:
    if path.stat().st_size > 20_000_000:
        raise ValueError("release exceeds audit size limit")
    content = path.read_bytes()
    if sha256(content).hexdigest() != RELEASE_SHA256:
        raise ValueError("not the inspected original publisher version 2 release")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        if archive.namelist() != ["new.csv"]:
            raise ValueError("unexpected archive member layout")
        if archive.getinfo("new.csv").file_size > 65_000_000:
            raise ValueError("CSV exceeds audit size limit")
        data = archive.read("new.csv")
    if sha256(data).hexdigest() != CSV_SHA256:
        raise ValueError("source CSV checksum mismatch")
    # The publisher version notes explicitly identify GBK; no encoding guessing.
    reader = csv.DictReader(io.StringIO(data.decode("gbk"), newline=""))
    sales, report = inspect_rows(reader, reader.fieldnames)
    report["source"] = {
        "url": SOURCE,
        "publisher": "Ruiqurm",
        "version": 2,
        "license": "CC BY-NC-SA 4.0",
        "initial_release": "2018-03-18",
        "version_release": "2018-07-07",
        "zip_sha256": RELEASE_SHA256,
        "csv_sha256": CSV_SHA256,
        "encoding": "gbk",
    }
    return sales, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if not output.is_relative_to(ROOT / "artifacts" / "analysis"):
        raise ValueError("output must remain under project artifacts/analysis")
    if output.exists():
        raise FileExistsError("refusing to overwrite evidence")
    _, report = inspect_release(args.archive)
    report["reader_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rows_by_month"}))


if __name__ == "__main__":
    main()
