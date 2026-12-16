"""Check independent policy replication."""

import json
import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_clamp as model
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-twins-20261214-v1.json"
PARENT_SHA = "3594935e6c0817e0cdfc17ad29033c9811b6a99cb6460cdb27d92e855bccec5e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_CLAMP_PROTOCOL_20261214.md"
PROTOCOL_SHA = "9753c883b8a7e1117a0578934f67978c7783ae1fdba29ffd93f4bd3bcfeb3459"


SOURCE = "docs/analysis/six-month/CITY_RESALE_CLAMP_SOURCES_20261214.json"
SOURCE_SHA = "6338ae15eff7163602a7e23282a5d01f7b1af1070a6d56657a73b31d0f649f5b"
EDICT = "city-resale-edict-20261214-v1.json"
BJ = timezone(timedelta(hours=8))


def local_day(stamp):
    d = datetime.fromisoformat(stamp)
    return d.astimezone(BJ).date() if d.tzinfo else d.date() + timedelta(days=1)


def parse(reports, cities):
    valid, missing = defaultdict(list), defaultdict(list)
    seen = set()
    ids = set()
    for r in reports:
        code = r["id"]
        if not re.fullmatch("AP[0-9]{18}", code) or code in ids:
            raise ValueError("invalid or duplicate document")
        ids.add(code)
        listed = date.fromisoformat(r["date"])
        linked = datetime.fromtimestamp(r["stamp"] / 1000, BJ).date()
        if linked > listed + timedelta(days=31):
            raise ValueError("late link")
        issued = date.fromisoformat(r["issued"])
        dates = [listed, issued, linked, date.fromisoformat(code[2:10])]
        dates.extend(local_day(r[key]) for key in ("created", "modified") if r[key])
        target = valid if r["created"] and r["modified"] else missing
        for key in ("html", "pdf"):
            stamp, digest = r[key]
            if datetime.fromisoformat(stamp).utcoffset() != BJ.utcoffset(
                None
            ) or not re.fullmatch("[0-9a-f]{64}", digest):
                raise ValueError("invalid retrieval record")
        taken = local_day(r["pdf"][0])
        if max(dates) > taken or local_day(r["html"][0]) > taken:
            raise ValueError("invalid retrieval date")
        for e in r["events"]:
            k = e["city"]
            ident = k + ":" + e["day"]
            day = date.fromisoformat(e["day"])
            if (
                ident in seen
                or k not in cities
                or day > max(listed, issued)
                or e["page"] not in (3, 4, 5)
                or not e["anchor"]
                or not e["scope"]
            ):
                raise ValueError("invalid or duplicate event")
            seen.add(ident)
            ready = max(*dates, day, date.fromisoformat(e["effective"] or e["day"]))
            if ready > taken:
                raise ValueError("event after retrieval")
            target[k].append(
                {
                    "id": ident,
                    "day": e["day"],
                    "ready": str(ready),
                    "sign": -1,
                    "effective": e["effective"],
                    "source": code,
                }
            )
    return dict(valid), dict(missing)


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    old = json.loads(_verified(OUTPUT_ROOT / EDICT, doc["inputs"][EDICT]))["events"]
    cities = set().union(*(book[min(book)]["ticks"].keys() for book in books))
    reports = json.loads(_verified(ROOT / SOURCE, SOURCE_SHA))["reports"]
    data, missing = parse(reports, cities)
    if (
        len(reports),
        sum(map(len, data.values())),
        sum(map(len, missing.values())),
    ) != (15, 13, 3):
        raise ValueError("unexpected replication sample")
    views = ((*books, data, old, missing), (*books[::-1], data, old, missing))
    results = {
        s: evaluate(s, proxy, markets, views, doc["publication_proxy"][s], model)
        for s in STAGES
    }
    for s, r in results.items():
        for key in ("results", "transfer"):
            for name, panel in r[key].items():
                base = doc["publication_proxy"][s][key][name]
                if any(
                    panel[q]["scores"]["O"] != base[q]["scores"]["B"]
                    for q in ("all", "recent")
                ):
                    raise ValueError("unmatched news control")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_clamp")
    out["sources"][SOURCE] = SOURCE_SHA
    out.update(events=data, incomplete=missing)
    return out


if __name__ == "__main__":
    run(build)
