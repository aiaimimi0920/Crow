"""Use a separate immutable OxCGRT commit per issue date."""

import json
from datetime import datetime
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from . import city_resale_openingclock as model
from .city_fold_harness import run
from .run_city_regime import _verified
from .run_city_resale_arrival import score
from .run_city_resale_flatfill import sources
from .run_city_resale_opening import DATA, DATA_SHA
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-openingedge-20261216-v1.json"
PARENT_SHA = "9616f44f509b1ce6bd44aa2bedf58c28224d5d04f4379f25a9708feb36afccc6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_OPENINGCLOCK_PROTOCOL_20261216.md"
PROTOCOL_SHA = "d689f71824f7ac619e771fd64a7935489dd8d28af13bca0de8b37e60296a57c9"
NEW = "docs/analysis/six-month/CITY_RESALE_OPENINGCLOCK_SOURCES_20261216.json"
NEW_SHA = "16a4146905a5e3a8e9d0b3b093807d1cfbce28501a346c1d1d82c4d0a624130e"
SOURCE = "scripts/analysis/city_resale_openingclock_source.py"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"].update({PROTOCOL: PROTOCOL_SHA, NEW: NEW_SHA})
    doc["code_sha256"][SOURCE] = sha256((ROOT / SOURCE).read_bytes()).hexdigest()
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    vintages = {
        "initial": json.loads(_verified(ROOT / DATA, DATA_SHA)),
        "revision": json.loads(_verified(ROOT / NEW, NEW_SHA)),
    }
    first = min(
        datetime.fromisoformat(v["retrieved"])
        for source in vintages.values()
        for v in source.values()
    )
    cal, _ = sources(doc, books)
    results = {}
    for stage, g in read(doc, PANEL).items():
        if first.date().isoformat() <= max(w["issued_on"] for w in g["windows"]):
            raise ValueError("review new retrieval")
        tape, donors, series = model.replay(
            g,
            cal,
            {"initial": 2, "revision": 1}[stage],
            vintages[stage],
            doc["publication_proxy"][stage],
        )
        z = results[stage] = score(g, tape, cal)
        z["policy"] = series
        z["control"] = {w["origin"]: w["control"] for w in tape if w["control"]}
        z["clock"] = {}
        for name in (*z["signal"], "peers"):
            control = name == "peers"
            keys = donors if control else set(g["groups"][name]) - donors
            q = z["clock"][name] = model.report(tape, keys, cal, control)
            r = q["parts"]["all"]
            arms = "BCD" if stage == "revision" else "CD"
            ok = all(
                r["P"]["net"] > r[a]["net"] and r["P"]["delta"] <= r[a]["delta"]
                for a in arms
            )
            ok &= (
                r["P"]["delta"] <= 0
                and min(
                    q[tag][k]
                    for tag in ("excluded", "no_beijing")
                    for k in ("net", "adverse")
                )
                > 0
            )
            z["checks"]["extra_" + name] = ok
    diff = model.changes(vintages["initial"], vintages["revision"])
    if (
        diff["filled"] != doc["changes"]["filled"]
        or diff["delayed_signal"] != doc["changes"]["added"]
    ):
        raise ValueError("unmatched later report")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_openingclock"
    )
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        earliest_policy_retrieval=first.isoformat(),
        timing=diff,
    )
    return out


if __name__ == "__main__":
    run(build)
