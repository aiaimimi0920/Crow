"""Lock the four new eligibility reports separately from the discovery cycle."""

import csv
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_quotaecho as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-arrival-20261216-v1.json"
PARENT_SHA = "844ace496686307659616863e23d09b4eed2da924291f59522d3534e066af383"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QUOTAECHO_PROTOCOL_20261216.md"
PROTOCOL_SHA = "ce82c05b878b3107347b4aca59a89ef198758417ee937fa1d674110bde2c3363"
INDEX = "docs/analysis/six-month/CITY_RESALE_QUOTAECHO_SOURCES_20261216.csv"
INDEX_SHA = "4b813b9729d0b39f56528472e4bbf35b788919e47921663a4116a158f2f74906"


def events(raw):
    result = {}
    for r in csv.DictReader(raw.decode("utf8").splitlines()):
        k = r["city"]
        edition = date.fromisoformat(r["edition"])
        announced = date.fromisoformat(r["announced"])
        effective = date.fromisoformat(r["effective"]) if r["effective"] else None
        stamp = datetime.fromisoformat(r["retrieved"])
        ready = max(edition, effective or edition)
        if (
            k in result
            or stamp.utcoffset() != timedelta(hours=8)
            or stamp.date() < ready
            or announced > edition
            or (effective and effective < announced)
        ):
            raise ValueError("ambiguous policy record")
        url = f"https://epaper.stcn.com/paper/zqsb/html/{edition:%Y-%m/%d}/content_{r['article']}.htm"
        result[k] = dict(r, id=k + str(edition), ready=str(ready), url=url, sign=-1)
    if set(result) != {"北京", "杭州", "成都", "深圳"}:
        raise ValueError("different coverage")
    return result


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    data = events(_verified(ROOT / INDEX, INDEX_SHA))
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, INDEX: INDEX_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    editions = sorted({r["edition"] for r in data.values()})
    first = min(r["retrieved"] for r in data.values())
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review report retrieval")
        tape = model.replay(g, stage, cal, books, data)
        z = results[stage] = score(g, tape, cal)
        z["policy"] = {a: model.compare(tape, a, editions) for a in "AN"}
        z["checks"]["batches"] = all(q["passed"] for q in z["policy"].values())
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_quotaecho"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        events=data,
        earliest_policy_retrieval=first,
    )
    return out


if __name__ == "__main__":
    run(build)
