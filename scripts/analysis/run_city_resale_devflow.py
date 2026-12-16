"""Rebuild devflow from verified inputs on the historical publication clock."""

import json
from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_devflow import replay
from .city_resale_devflow_source import FACTS, QUOTES, QUOTES_SHA
from .run_city_regime import _verified
from .run_city_resale_flatfill import sources
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_streakjoint import PARENT as LAYER
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-devgap-20261216-v1.json"
PARENT_SHA = "a7bc7ab1ba20914c78f0af511b36316e47610f2ca521d5034494056a4334e622"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DEVFLOW_PROTOCOL_20261216.md"
PROTOCOL_SHA = "c245395bf67d2c6f11d9160aa6d6fff71d6010573a8beeb12e17113b776b2e64"


def build():
    doc, _, _, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    cal, _ = sources(doc, books)
    panel, old = read(doc, PANEL), read(doc, LAYER)
    digest = "9ab2a4113f5a3f13162c27cbab8a30fef116d5c6c07b32cbfdf7228c137c5bcf"
    doc["sources"][FACTS] = digest
    key = "scripts/analysis/city_resale_devflow_source.py"
    doc["code_sha256"][key] = sha256((ROOT / key).read_bytes()).hexdigest()
    facts = json.loads(_verified(ROOT / FACTS, digest))
    if facts["quotes_sha"] != QUOTES_SHA or doc["sources"][QUOTES] != QUOTES_SHA:
        raise ValueError("different quotes")
    quotes = json.loads(_verified(ROOT / QUOTES, QUOTES_SHA))["companies"]
    original = read(doc, "city-resale-devquote-20261216-v1.json")
    if (
        max(w["issued_on"] for g in panel.values() for w in g["windows"])
        >= doc["earliest_developer_retrieval"][:10]
    ):
        raise ValueError("review original timing")
    results = replay(
        panel, old, cal, doc["publication_proxy"], original, quotes, facts["values"]
    )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_devflow")
    out.update(
        earliest_developer_retrieval=doc["earliest_developer_retrieval"],
        post_hoc=True,
        independent_city_verified=False,
    )
    return out


if __name__ == "__main__":
    run(build)
