"""Score the predeclared recovery rule on the unchanged two-panel calendar."""

from __future__ import annotations

import argparse
import json
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_decay_stability import DRAWS, SEED
from .city_sales import calendar, score, signal
from .city_sales_metrics import decision, summary
from .run_city_equity import BASE, BASE_SHA
from .run_city_regime import _verified
from .run_city_sales_source import INDEX, INDEX_SHA, MONTHS, PROTOCOL, PROTOCOL_SHA

SOURCE = OUTPUT_ROOT / "city-sales-source-20261213-v1.json"
SOURCE_SHA = "4fa4080edf18973b966afc318d7233ae54ee1351445908a24c01b901466930c2"


def study(base: dict, records: list[dict]) -> dict:
    proxy: dict[str, dict] = {}
    public = calendar(records, "publication_proxy")
    actual = calendar(records, "retrieval")
    for panel, n in (("primary", 175), ("external", 156)):
        proxy[panel] = {}
        for stage in ("initial", "revision"):
            old = base["publication_proxy"][panel][stage]["windows"]
            if base["retrieval"][panel][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(
                signal(actual, date.fromisoformat(w["issued_on"]))["status"] != "unseen"
                for w in old
            ):
                raise ValueError("unexpected actual-day record")
            rows = [score(w, stage, public) for w in old]
            recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
            if len(rows) != n or len(recent) != 70:
                raise ValueError("different prior calendar")
            proxy[panel][stage] = {
                "windows": rows,
                "all": summary(rows),
                "recent": summary(recent),
            }
    return proxy


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    source = json.loads(_verified(SOURCE, SOURCE_SHA))
    base = json.loads(_verified(BASE, BASE_SHA))
    if (
        source["protocol_sha256"] != PROTOCOL_SHA
        or source["inputs"] != {INDEX.name: INDEX_SHA}
        or tuple(x["observation_month"] for x in source["sources"]) != MONTHS
    ):
        raise ValueError("different sales coverage")
    inputs = {**base["inputs"], **source["inputs"]}
    for name, digest in inputs.items():
        _verified(OUTPUT_ROOT / name, digest)
    for prior in (source, base):
        for name, digest in prior["code_sha256"].items():
            _verified(ROOT / name, digest)
    code = {**base["code_sha256"], **source["code_sha256"]}
    for module in (
        "city_sales",
        "city_sales_metrics",
        "run_city_sales",
        "city_equity",
        "run_city_equity",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = study(base, source["sources"])
    panels = {k: decision(g) for k, g in proxy.items()}
    return {
        "kind": "public_resale_national_recovery_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {**inputs, BASE.name: BASE_SHA, SOURCE.name: SOURCE_SHA},
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": base["retrieval"],
        "publication_proxy": proxy,
        "decision": {
            "panels": panels,
            **{
                k: all(c[k] for c in panels.values())
                for k in ("rule_passed", "candidate_passed")
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    text = json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    with path.open("x", encoding="utf-8", newline="\n") as out:
        out.write(text)
    print(path, sha256(text.encode()).hexdigest(), result["decision"])


if __name__ == "__main__":
    main()
