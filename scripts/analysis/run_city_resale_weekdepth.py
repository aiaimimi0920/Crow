"""Compare volume signals in two reporting systems."""

import json
from datetime import date, datetime

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_weekdepth as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .city_weekly_turnover import LINK, ZONE
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_turnspan import FACTS, FACTS_SHA
from .run_city_resale_turnspan_source import reports

PARENT = "city-resale-signedrelease-20261214-v1.json"
PARENT_SHA = "c8bf3994fba0518a58ebd7d72e3d957d9ca0d3c1e72658aa153b9bf5ee9665a7"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_WEEKDEPTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0514d20dea81a303fef9a342e606d2fcbdd914e6415827a8411b225ba3392e0e"


def weeks():
    raw = json.loads(_verified(OUTPUT_ROOT / FACTS, FACTS_SHA))
    seen = set()
    rows = []
    for r, f in zip(reports(), raw["sources"], strict=True):
        link = LINK.fullmatch(r["url"])
        if (
            not link
            or link[1] != f["code"]
            or r["sha256"] != f["sha256"]
            or r["end"] in seen
        ):
            raise ValueError("weekly source mismatch")
        seen.add(r["end"])
        ready = max(
            r["listed"],
            date.fromisoformat(r["cover"]),
            date.fromisoformat(r["file_day"]),
            datetime.fromtimestamp(int(link[2]) / 1000, ZONE).date(),
        )
        rows.append((r["end"], ready, r["vendor"], f["cities"]))
    return rows, raw["input_available_at"]


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    actual, _, _, taken = history(doc)
    rows, extracted = weeks()
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), actual, rows) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_weekdepth"
    )
    out.update(weekly_extracted=extracted, clock_checked_at=taken)
    return out


if __name__ == "__main__":
    run(build)
