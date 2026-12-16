"""Check synchronized registration volume and resale-price changes."""

import csv
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from uuid import UUID

from src.analysis.six_month.__main__ import ROOT
from src.analysis.six_month.contracts import add_months

from . import city_registered_volume as activity
from . import city_resale_signeddepth as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_contract_gaps import SOURCE, SOURCE_SHA
from .run_city_regime import _verified
from .run_city_resale_churn import compare
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-mixchange-20261214-v1.json"
PARENT_SHA = "2768af095eac96f7217f305286e7153eb5bf28db7e423e39d2cd7ff42629f5ca"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SIGNEDDEPTH_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5a3a70b9926f4bb46935cce70dc9c15c0e415580bd37d3ab802d0e76975f7c9c"


CLOCK = ROOT / "docs/analysis/six-month/CITY_RESALE_SIGNEDDEPTH_CLOCK_20261214.csv"
CLOCK_SHA = "2cb5faba47933ef97097c918091b16dd455b69f0bc7939a05014799bdeef2c81"
RECHECK = CLOCK.with_name("CITY_SHENZHEN_CONTRACT_RECHECK_SOURCES_20261213.csv")
RECHECK_SHA = "8629e7cda1641a95401c25c5f046d7495e21ab93e0348659e483d6fcb33982a6"
MODULE = "scripts/analysis/city_registered_volume.py"
MODULE_SHA = "8038f337b2bcd1b671f5484bf99c4c5a4c85978fc7f110162c858daa9c57a1e8"
ZONE = timezone(timedelta(hours=8))


def minted(url):
    prefix = "https://www.szfzx.org/article/"
    key = UUID(url.removeprefix(prefix))
    if key.version != 1 or url != prefix + key.hex.upper():
        raise ValueError("unsupported report identifier")
    stamp = datetime(1582, 10, 15, tzinfo=timezone.utc) + timedelta(
        microseconds=key.time // 10
    )
    return stamp.astimezone(ZONE).date()


def read(path, digest):
    return list(
        csv.DictReader(_verified(path, digest).decode().splitlines(), strict=True)
    )


def audit_clock():
    rows = read(CLOCK, CLOCK_SHA)
    result = {}
    for r in rows:
        url = r["url"]
        taken = datetime.fromisoformat(r["retrieved_at"])
        if (
            str(minted(url)) != r["uuid_day"]
            or url in result
            or taken.utcoffset() != timedelta(hours=8)
            or max(date.fromisoformat(r["listed"]), minted(url)) > taken.date()
        ):
            raise ValueError("invalid association clock")
        result[url] = r
    return result


def history(doc):
    _verified(ROOT / MODULE, MODULE_SHA)
    doc["code_sha256"][MODULE] = MODULE_SHA
    for path, digest in (
        activity.FILES | {CLOCK: CLOCK_SHA, RECHECK: RECHECK_SHA, SOURCE: SOURCE_SHA}
    ).items():
        doc["sources"][path.relative_to(ROOT).as_posix()] = digest
    verified = audit_clock()
    base = activity.sources()
    for k, path, digest in (
        ("北京", SOURCE, SOURCE_SHA),
        ("深圳", RECHECK, RECHECK_SHA),
    ):
        for r in read(path, digest):
            if r["verification"] != "direct" or r.get("kind", "signed") != "signed":
                continue
            m = date.fromisoformat(r["observation_month"] + "-01")
            entry = activity.Record(
                m,
                add_months(m, 1) - timedelta(days=1),
                date.fromisoformat(r["public_by_day"]),
                int(r["units"]),
            )
            base[k].setdefault(m, []).append(entry)
    strict = {k: {m: list(seq) for m, seq in v.items()} for k, v in base.items()}
    changes = []
    for r in activity.read(activity.SHENZHEN) + activity.read(activity.EARLY):
        if not r["url"].startswith("https://www.szfzx.org/"):
            continue
        row = verified[r["url"]]
        if (
            row["sha256"] != r["sha256"]
            or row["listed"] != r["public_by_day"]
            or row["evidence_url"] != r["url"]
        ):
            raise ValueError("different association edition")
        m = date.fromisoformat(r["observation_month"] + "-01")
        seq = strict["深圳"][m]
        old = date.fromisoformat(r["public_by_day"])
        new = max(old, minted(r["url"]))
        (idx,) = [
            i
            for i, v in enumerate(seq)
            if v.public == old and v.units == int(r["units"])
        ]
        seq[idx] = replace(seq[idx], public=new)
        changes.append([r["observation_month"], str(old), str(new)])
    return strict, base, changes, max(r["retrieved_at"] for r in verified.values())


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    records = supplies(doc)
    actual, printed, changes, taken = history(doc)
    result = compare(
        doc,
        proxy,
        markets,
        model,
        {"D": "D", "A": "A"},
        [((pair, records), actual, printed) for pair in calendars(doc, books)],
    )
    out = receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_signeddepth"
    )
    out.update(clock_changes=changes, clock_checked_at=taken)
    return out


if __name__ == "__main__":
    run(build)
