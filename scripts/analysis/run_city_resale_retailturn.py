"""Replay the archive-day and byline-day retail timing experiments."""

import csv
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from .city_fold_harness import run
from .city_resale_lowsplit import book
from .city_resale_retailturn import metrics, passes, study, timeline
from .city_retail_source import PERIODS
from .run_city_regime import _verified
from .run_city_resale_lowsplit import ECHO
from .run_city_resale_lowsplit import PARENT as BLEND
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-lowsplit-20261215-v1.json"
PARENT_SHA = "f4c3add3784af970630a4cc4c253ef15b070047b81c139ffc123917fe76f794c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RETAILTURN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "ee8bb2ba561e61b06984cb4b3e242c0d05b7750b8e144e7aa5b0c3d7544dd2d3"
SOURCE = "docs/analysis/six-month/nbs-home-retail-20261215.csv"
SOURCE_SHA = "9bf3d4c04655da6d1bc8bd07018cf05760c06f2ba270a3ea1b2dc08371b621ac"


def panel(old, split, groups, prices, stage, events):
    ref = old["all"]
    cities = set(ref["by_city"])
    first = date.fromisoformat(ref["first"])
    days = [str(add_months(first, i)) for i in range(ref["n"] // len(cities))]
    if days[-1] != ref["last"] or len(cities) * len(days) != ref["n"]:
        raise ValueError("unbalanced dates")
    rows = np.array(
        [
            metrics(groups[t], cities, prices, stage, t)
            if t in groups
            else np.zeros((4, 5))
            for t in days
        ]
    )
    for tag, m in (("all", len(days)), ("last32", 32)):
        p = split[tag]["P"]
        if not np.allclose(
            rows[-m:, 0, :3].sum(0),
            [p[k] for k in ("slots", "captured", "lost")],
            rtol=0,
            atol=1e-10,
        ):
            raise ValueError("unmatched alert counts")
    result = {
        clock: {
            tag: study(days[-m:], rows[-m:], len(cities), signals)
            for tag, m in (("all", len(days)), ("last32", 32))
        }
        for clock, signals in events.items()
    }
    result["baseline"] = {a: ref["scores"][a] for a in "LBN"}
    return result


def build():
    doc, proxy, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    data = list(
        csv.DictReader(_verified(ROOT / SOURCE, SOURCE_SHA).decode().splitlines())
    )
    if [r["period"] for r in data] != [str(t)[:7] for t in PERIODS]:
        raise ValueError("retail calendar changed")
    doc["sources"].update({SOURCE: SOURCE_SHA, PROTOCOL: PROTOCOL_SHA})
    code = "scripts/analysis/city_retail_source.py"
    doc["code_sha256"][code] = sha256((ROOT / code).read_bytes()).hexdigest()

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    prior, refs = read(BLEND), read(ECHO)
    days = [w["origin"] for w in proxy["primary"]["initial"]["windows"]]
    if timeline(data, days, "retrieval") or any(
        v["windows"] for g in doc["retrieval"].values() for v in g.values()
    ):
        raise ValueError("review matured retrieval windows")
    events = {clock: timeline(data, days, clock) for clock in ("archive", "published")}
    results = {}
    for s, g in prior.items():
        old = g["results"]
        pools = {
            k: book(old[k]["ledger"], refs[s]["results"][k]["ledger"])
            for k in ("joint", "market52", "market16")
        }
        stats = {
            k: panel(
                v,
                doc["publication_proxy"][s]["results"][k],
                pools.get(k, pools["joint"]),
                books[k == "market16"],
                s,
                events,
            )
            for k, v in old.items()
        }
        if len(stats) != 5:
            raise ValueError("missing panels")
        results[s] = {
            "results": stats,
            "checks": {
                k: passes(stats[k]["archive"], k == "primary")
                for k in ("joint", "market16", "primary")
            },
        }
    if set(results) != {"initial", "revision"}:
        raise ValueError("missing stage")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_retailturn"
    )
    out.update(
        news_available_at=max(
            doc["news_available_at"], max(r["retrieved_at"] for r in data)
        ),
        signals=events,
        independent_city_verified=False,
        timing_passed=out["passed"],
        passed=False,
    )
    return out


if __name__ == "__main__":
    run(build)
