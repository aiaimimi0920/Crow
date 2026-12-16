"""Check dated policy effects without using undated reports as active rules."""

import csv
import io
import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_edict as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .city_weekly_turnover import calendar
from .run_city_regime import _verified
from .run_city_resale_close import SOURCE as CLOSE
from .run_city_resale_pulse import SOURCE as OPEN
from .run_city_resale_trail import corrected, receipt
from .run_city_weekly_turnover import SOURCE as WEEKLY

PARENT = "city-resale-close-20261214-v2.json"
PARENT_SHA = "0be4c675bd28f41b37275dd42cd22597848f59e57abea45d14d5ee26d955e688"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDICT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "f40aa6f507ca091bd354c9920aaa47d4773ff038f14963daff9995daa818954d"


SOURCE = "docs/analysis/six-month/CITY_RESALE_EDICT_SOURCES_20261214.csv"
SOURCE_SHA = "569fa59460a4bf9d04c471d36a4752415397293da3a12f515e06021a80ae183c"
COLUMNS = "city,listed,page,sign,kind,effective,anchor,scope,source,sha256,checked"


def documents(doc):
    def read(key):
        return _verified(ROOT / key, doc["sources"][key])

    refs = {}
    for path in (OPEN, CLOSE):
        for r in json.loads(read(path))["reports"]:
            if r["status"] == "candidate":
                refs[r["id"]] = (r["date"], r["visible"], r["pdf"][1], r["pdf"][0])
    raw = read(WEEKLY.relative_to(ROOT).as_posix())
    weekly = calendar(raw)
    for r in csv.DictReader(io.StringIO(raw.decode())):
        if r["status"] == "selected":
            src = weekly[r["listed"][:7]]
            refs[src["code"]] = (
                r["listed"],
                src["public"],
                r["sha256"],
                r["verified_at"],
            )
    return refs


def parse(raw, refs, cities):
    rows = csv.DictReader(io.StringIO(raw.decode()), strict=True)
    if rows.fieldnames != COLUMNS.split(","):
        raise ValueError("unexpected policy columns")
    data = defaultdict(list)
    seen = set()
    for r in rows:
        city, t, k = r["city"], r["listed"], r["source"]
        ident = city + ":" + t
        if None in r or None in r.values() or ident in seen or city not in cities:
            raise ValueError("duplicate or unknown policy")
        if (
            r["kind"] not in ("credit", "quota", "lock")
            or r["sign"] not in ("1", "-1")
            or not r["anchor"]
            or not r["scope"]
        ):
            raise ValueError("invalid policy definition")
        if not re.fullmatch("[0-9a-f]{64}", r["sha256"]):
            raise ValueError("missing source digest")
        stamp = datetime.fromisoformat(r["checked"])
        if k in refs:
            listed, public, h, taken = refs[k]
            if (t, r["sha256"], r["checked"]) != (listed, h, taken) or int(
                r["page"]
            ) < 1:
                raise ValueError("source mismatch")
            public = max(public, date.fromisoformat(k[2:10]).isoformat())
        else:
            if (
                city != "武汉"
                or r["page"] != "0"
                or not re.fullmatch(
                    r"https://www[.]wuhan[.]gov[.]cn/sy/(?:whyw|kwh)/[0-9]{6}/t"
                    + t.replace("-", "")
                    + r"_[0-9]+[.]shtml",
                    k,
                )
            ):
                raise ValueError("unknown direct source")
            public = t
        ready = max(
            date.fromisoformat(public), date.fromisoformat(r["effective"] or public)
        )
        if stamp.utcoffset() != timedelta(hours=8) or ready > stamp.date():
            raise ValueError("invalid evidence chronology")
        seen.add(ident)
        data[city].append(
            {
                "id": ident,
                "ready": str(ready),
                "sign": int(r["sign"]),
                "kind": r["kind"],
                "effective": r["effective"] or None,
            }
        )
    return dict(data)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    data = parse(_verified(ROOT / SOURCE, SOURCE_SHA), documents(doc), cities)
    views = ((*books, data), (*books[::-1], data))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edict")
    out["sources"][SOURCE] = SOURCE_SHA
    out["events"] = data
    return out


if __name__ == "__main__":
    run(build)
