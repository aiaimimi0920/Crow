"""Check whether small homes lead cross-city rebounds."""

import json
from datetime import date

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_sizesort as model
from .city_breadth_source import BANDS
from .city_fold_harness import run
from .city_paired_bands import RESALE
from .city_resale_leadgap import calendars
from .city_resale_sizesort_source import PROTOCOL, PROTOCOL_SHA
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt
from .run_city_transfer import SOURCE, SOURCE_SHA
from .run_city_transfer_source import release

PARENT = "city-resale-timingcap-20261214-v1.json"
PARENT_SHA = "0af744c91e72900ee21b85e260cb19c2b248d235aa592eb5cc514617a1b1e8dd"
FACTS = "city-resale-sizesort-source-20261214-v1.json"
FACTS_SHA = "97d5a08d6b2e8ba15327878082630eb6d0f07a86f737dbacf7a963b93ca06203"
LIST_SHA = "bc941cc8bbe4a9eab1dd5aadb712ad36a26f1e0d5cadedf96c45059c726ca4f7"


def assemble(cal, records):
    sizes = {m: {} for m in cal}
    for r in records:
        m = date.fromisoformat(r["observation_month"] + "-01")
        if m not in cal or release(r) != cal[m]["public_by_day"]:
            raise ValueError("unmatched band clock")
        for k in r["bands"][BANDS[0]]:
            if k in sizes[m]:
                raise ValueError("duplicate size series")
            ticks = [
                None if r["bands"][b][k] is None else round(r["bands"][b][k] * 10)
                for b in BANDS
            ]
            if k == "大理" and m == date(2017, 2, 1):
                ticks[0] = None
            sizes[m][k] = ticks
    if any(v.keys() != cal[m]["ticks"].keys() for m, v in sizes.items()):
        raise ValueError("incomplete size panel")
    return sizes


def sizes(doc, books):
    records = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    for f, h in (
        ("scripts/analysis/city_paired_bands.py", LIST_SHA),
        ("scripts/analysis/city_resale_sizesort_source.py", records["script_sha256"]),
    ):
        _verified(ROOT / f, h)
        doc["code_sha256"][f] = h
    if (
        records["parent_sha256"] != SOURCE_SHA
        or records["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("unexpected reference source")
    for a, b in zip(
        records["sources"],
        json.loads(_verified(SOURCE, SOURCE_SHA))["sources"],
        strict=True,
    ):
        if any(
            a[k] != b[k] for k in ("observation_month", "public_by_day", "size_pages")
        ):
            raise ValueError("different source pages")
    doc["inputs"][FACTS] = FACTS_SHA
    rows = (
        r
        for name in RESALE
        for r in json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "sources"
        ]
    )
    return [assemble(books[0], rows), assemble(books[1], records["sources"])]


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    extra = list(zip(calendars(doc, books), sizes(doc, books), strict=True))
    result = compare(doc, proxy, markets, model, {"D": "D"}, extra)
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_sizesort"
    )


if __name__ == "__main__":
    run(build)
