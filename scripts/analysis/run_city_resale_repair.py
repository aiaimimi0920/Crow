"""Quarantine a repeated NBS table, retaining both language versions and frozen scores."""

import json
from datetime import date
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_repair import compare, repair, scan, study
from .city_transfer_tables import read_page
from .run_city_contract_crossing import BASE
from .run_city_pmi_dated import RESALE
from .run_city_pmi_once import SOURCE as REFERENCE
from .run_city_regime import _verified

PARENT = "city-price-grid-20261214-v1.json"
PARENT_SHA = "5c6787e2128a2f17e291e539c14e47871b5f15bca3127c48bda3b71e32a0c025"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_REPAIR_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a1c56a4637c8a1ded5e394e24ae58729c182d4628650226e3ddb10fcaad5d617"
PAGES = {
    "cn": (
        "https://www.stats.gov.cn/sj/zxfb/202302/t20230203_1898939.html",
        "7b6451f28654995a4ced27455ca749db6544d73360917d45435627cd38ba0557",
        "2026-12-14T01:13:25.920908+08:00",
    ),
    "en": (
        "https://www.stats.gov.cn/english/PressRelease/201510/t20151023_1261007.html",
        "257d40117c0d904bd765a9f9ffa5850115fcebffdb7f7b2ea10e25c211815836",
        "2026-12-12T17:29:24.351100+08:00",
    ),
}


def build():
    _verified(ROOT / PROTOCOL, PROTOCOL_SHA)
    doc = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    for f, h in {**doc["sources"], **doc["code_sha256"]}.items():
        _verified(ROOT / f, h)
    inputs = {**doc["inputs"], PARENT: PARENT_SHA}
    data = {}
    for f, h in inputs.items():
        path = OUTPUT_ROOT / f
        raw = _verified(path, h)
        if path in (BASE, RESALE, REFERENCE):
            data[path] = json.loads(raw)
    pages = {}
    for lang, (_, h, _) in PAGES.items():
        name = f"city-resale-sep2015-{lang}-20261214-v1.html"
        inputs[name] = h
        pages[lang] = read_page(_verified(OUTPUT_ROOT / name, h), h)
    diff = compare(**pages)
    old = [
        {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in data[path]["sources"]
        }
        for path in (RESALE, REFERENCE)
    ]
    new = [repair(cal, diff["III"]["changes"]) for cal in old]
    code = doc["code_sha256"].copy()
    for module in ("city_resale_repair", "run_city_resale_repair"):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    return {
        "kind": "city_resale_repair_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": inputs,
        "code_sha256": code,
        "sources": doc["sources"],
        "pages": {
            k: {"url": u, "sha256": h, "retrieved_at": stamp}
            for k, (u, h, stamp) in PAGES.items()
        },
        "tables": diff,
        "checks": {
            name: {"before": scan(a), "after": scan(b)}
            for name, a, b in zip(("main", "reference"), old, new, strict=True)
        },
        "publication_proxy": study(
            data[BASE]["publication_proxy"], old, new, doc["publication_proxy"]
        ),
        "frozen_model_retrained": False,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "sensitivity_only": True,
        "passed": False,
    }


if __name__ == "__main__":
    run(build)
