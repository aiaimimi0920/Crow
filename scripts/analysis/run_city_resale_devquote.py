"""Rebuild devquote from verified inputs on the historical publication clock."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_devquote import replay
from .city_resale_devquote_source import BANKS, CALENDAR_SHA, FACTS
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-bulltwin-20261216-v1.json"
PARENT_SHA = "880a8151afec5f564eee20a2d78704ea17ff44d95d9384fd55243117aff3c831"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEVQUOTE_PROTOCOL_20261216.md"
PROTOCOL_SHA = "63a038d2e48bcc1a3fc04d0e918eb09326085941497948a5f64644e0b493994d"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    digest = "ac2bf6342b5f324c5be44c1e651b388485c97f2ff2694a772b21827e610c6e57"
    doc["sources"][FACTS] = digest
    key = "scripts/analysis/city_resale_devquote_source.py"
    doc["code_sha256"][key] = sha256((ROOT / key).read_bytes()).hexdigest()
    facts = json.loads(_verified(ROOT / FACTS, digest))
    if facts["calendar_sha"] != CALENDAR_SHA or doc["sources"][BANKS] != CALENDAR_SHA:
        raise ValueError("different calendar")
    days = json.loads(_verified(ROOT / BANKS, CALENDAR_SHA))["days"]
    first = min(
        x["retrieved"]
        for v in facts["companies"].values()
        for x in [v["filing"], *v.get("raw", {}).values()]
    )
    if max(w["issued_on"] for g in panel.values() for w in g["windows"]) >= first[:10]:
        raise ValueError("review developer clock")
    previous = read(doc, "city-resale-bullrelease-20261216-v1.json")
    results = replay(panel, old, cal, doc["publication_proxy"], days, facts, previous)
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_devquote"
    )
    out.update(
        earliest_developer_retrieval=first,
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
