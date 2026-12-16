"""Audit matched switches before fitting to sparse volume panels."""

import json

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_pathcross as model
from . import run_city_resale_close as close
from . import run_city_resale_monthly as monthly
from . import run_city_resale_pulse as pulse
from .city_fold_harness import run
from .city_resale_drainshock import reports
from .city_resale_monthly_source import CITIES
from .city_resale_pathvolume import edition
from .city_resale_pulse import select
from .run_city_regime import _verified
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_pathdip import PARENT as VOLUME
from .run_city_resale_pathvolume import PARENT as LOCAL
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathmargin-20261216-v1.json"
PARENT_SHA = "465c7e004d0d0308f2e419956160f0b01066fb2952f605e1e5a1a75026e04cda"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHCROSS_PROTOCOL_20261216.md"
PROTOCOL_SHA = "1aacd8a072b84e172a12d28555d6c401ac5dcc6020758023be5141256d0e1035"


def editions(doc, panel, volume):
    early, late, full = [
        json.loads(_verified(ROOT / mod.SOURCE, mod.SOURCE_SHA))
        for mod in (pulse, close, monthly)
    ]
    first = min(
        r["pdf"][0]
        for source in (early, late, full)
        for r in source["reports"]
        if r["status"] != "late_link"
    )
    gj = reports({**doc, "publication_proxy": panel})
    first = min(first, *(r["retrieved"] for r in gj))
    weekly, closes = select(early), close.model.select(late)
    data, _ = monthly.parse(full["reports"], CITIES)
    out = {}
    for ref in volume["initial"]["tables"]:
        t = ref["origin"]
        sources = model.extra(t, closes, gj)
        kind, key, votes = edition(t, weekly, data)
        if (kind, key, votes) != (ref["kind"], ref["key"], ref["votes"]):
            raise ValueError("different source")
        if votes and kind == "monthly":
            rows = data[key]["cities"]
            sources[kind] = (
                key,
                rows[next(iter(votes))]["vendor"],
                {k: rows[k]["mom"] for k in votes},
            )
        elif votes and kind == "weekly":
            rows = weekly[t[:7]]["rows"]
            sources[kind] = (key, "wind", {k: rows[k][3] for k in votes})
        if sources:
            out[t] = sources
    return first, out


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    panel, local, volume = [read(doc, f) for f in (PANEL, LOCAL, VOLUME)]
    first, tape = editions(doc, panel, volume)
    results = {}
    for stage, g in panel.items():
        if max(w["issued_on"] for w in g["windows"]) >= first[:10]:
            raise ValueError("review volume retrieval")
        scores = local[stage]["forecasts"]
        for ref, row in zip(volume[stage]["tables"], scores, strict=True):
            if (
                ref["origin"] != row["origin"]
                or set(ref["matched"]) != ref["votes"].keys() & row["rows"].keys()
            ):
                raise ValueError("different matched cities")
        results[stage] = {
            "checks": {"predictive": False},
            "cross": model.audit(g["windows"], g["groups"], scores, tape, CITIES),
        }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathcross"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        diagnostic_only=True,
        earliest_volume_pdf=first,
        editions=tape,
    )
    return out


if __name__ == "__main__":
    run(build)
