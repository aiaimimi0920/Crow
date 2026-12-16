"""Check absolute and excess acceleration across four dated calendars."""

import json
from datetime import date, datetime, timedelta, timezone

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT
from src.analysis.six_month.contracts import add_months

from . import city_resale_bjshift as model
from .city_fold_harness import run
from .city_resale_bjratio import replay
from .city_resale_firstdip import path
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_bjratio import PARENT as HALF
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bjratio-20261216-v1.json"
PARENT_SHA = "8b9029c8b93ca9ef370a004d2fa08ecb3cb48c1a39ddc695a7acf14d0c5694c4"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BJSHIFT_PROTOCOL_20261216.md"
PROTOCOL_SHA = "3c9888c40b53281d87d9247b5f7307413c63126787f2a2a3a75189001d93c749"
TABLE = "docs/analysis/six-month/CITY_RESALE_BJSHIFT_SOURCES_20261216.json"
TABLE_SHA = "0aff223c4acc6c3243145b99b60481280504f4694061bf183443c7403cbd56f0"


def notices():
    items = json.loads(_verified(ROOT / TABLE, TABLE_SHA))
    for k, r in items.items():
        d = date.fromisoformat(r["published"])
        stamp = datetime.fromisoformat(r["verified_at"])
        year = 2014 if k == "apec" else int(k) - 1
        if (
            d.year != year
            or stamp.date() <= d
            or stamp.utcoffset() != timedelta(hours=8)
            or stamp > datetime.now(timezone.utc)
        ):
            raise ValueError("wrong calendar clock")
    return items


def cases(cal):
    details = {}
    months = set()
    for t in ("2014-11", "2014-12"):
        dates = [add_months(date.fromisoformat(t + "-01"), i) for i in range(1, 7)]
        months.update(str(d)[:7] for d in dates)
        ticks = [cal[d][1]["北京"] for d in dates]
        details[t] = {"ticks": ticks, **path(ticks)}
    return {"paths": details, "months": sorted(months)}


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, TABLE: TABLE_SHA})
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel = read(doc, PANEL)
    items = notices()
    half = json.loads(_verified(OUTPUT_ROOT / HALF, doc["inputs"][HALF]))
    views = model.plan(half["snapshots"], items)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= min(
            r["verified_at"][:10] for r in items.values()
        ):
            raise ValueError("review actual retrieval")
        z = results[stage] = score(g, replay(g, views), cal)
        parent = doc["publication_proxy"][stage]["rows"]
        if z["rows"].keys() != parent.keys() or any(
            ("D" in b["北京"]["actions"]) != ("D" in parent[t]["北京"]["actions"])
            for t, b in z["rows"].items()
        ):
            raise ValueError("unmatched prior actions")
        q = z["stress"] = model.stress(z["audit"]["primary"]["ledger"])
        s = z["results"]["primary"]["all"]["scores"]
        z["checks"]["extra"] = (
            all(
                s["P"]["hits"] > s[a]["hits"] and s["P"]["mae_pp"] <= s[a]["mae_pp"]
                for a in "BCD"
            )
            and min(q["outside"]["net"], q["outside"]["adverse"], q["dated"]["net"]) > 0
        )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_bjshift")
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        cases=cases(cal),
        calendar_available_at=max(r["verified_at"] for r in items.values()),
    )
    return out


if __name__ == "__main__":
    run(build)
