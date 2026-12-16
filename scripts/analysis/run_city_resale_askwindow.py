"""Run the sealed monthly corroboration audit, with no changes to issued calls."""

import csv
import json
from io import StringIO

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_askwindow import compare, holiday, register
from .city_resale_landentry import GROUPS
from .run_city_regime import _verified
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-askcredit-20261217-v1.json"
PARENT_SHA = "dd87e8a2990b33181e2e00933f91f7956445ca02ed6be33279b7b8891b2d221b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ASKWINDOW_PROTOCOL_20261217.md"
PROTOCOL_SHA = "67ee208d7eaea6c89c4a2e402cbe6113393765a9a22f9c1795ee20a901d14eec"
SOURCE = "docs/analysis/six-month/CITY_RESALE_ASKWINDOW_SOURCES_20261217.csv"
SOURCE_SHA = "728c02b0345a649a6068b1048c90084a45b824eb34b6a22a97faaef4f1b243f1"
SCHEDULE = "docs/analysis/six-month/CITY_RESALE_BJSHIFT_SOURCES_20261216.json"
NEWS = "docs/analysis/six-month/CITY_RESALE_ASKTURN_SOURCES_20261215.csv"


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clocks")
    panel = read(doc, PANEL)
    rows = register(
        _verified(ROOT / SOURCE, SOURCE_SHA),
        panel["revision"]["windows"][-1]["issued_on"],
    )
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, SOURCE: SOURCE_SHA})
    results = {}
    for stage, prior in doc["publication_proxy"].items():
        seq = [w["origin"] for w in panel[stage]["windows"]]
        z = results[stage] = {"checks": {"independent": False}}
        for k in GROUPS:
            q = z[k] = compare(prior[k], seq if k == "primary" else seq[19:], rows)
            s = q["all"]["arms"]["S"]
            z["checks"][k] = (
                min(s[j] for j in ("net", "delayed_net", "drop_report", "drop_six")) > 0
                and s["mae"] <= q["all"]["base"]["mae"]
                and q["recent"]["arms"]["S"]["net"] >= 0
            )
        z["checks"]["transfer"] = (
            sum(
                n > 0 for k in GROUPS for n in z[k]["all"]["arms"]["S"]["city"].values()
            )
            >= 2
        )
    calendar = json.loads(_verified(ROOT / SCHEDULE, doc["sources"][SCHEDULE]))
    news = _verified(ROOT / NEWS, doc["sources"][NEWS]).decode("utf8")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_askwindow"
    )
    out.update(
        post_hoc=True,
        independent_city_verified=False,
        holiday=holiday(calendar["2013"], csv.DictReader(StringIO(news))),
        exclusions=[
            {k: r[k] for k in ("id", "city", "exclude")} for r in rows if r["exclude"]
        ],
    )
    return out


if __name__ == "__main__":
    run(build)
