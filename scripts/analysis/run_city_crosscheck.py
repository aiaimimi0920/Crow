"""Replay locked Chinese resale calls against pre-issue financial information."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_credit import schedule
from .city_crosscheck import CONTROLS, Reports, evaluate
from .city_decay_stability import DRAWS, SEED
from .city_equity_source import INDEX_SHA, load
from .city_liquidity import calendar
from .city_paired_study import decision
from .run_city_credit import AS_OF, CREDIT, CREDIT_SHA
from .run_city_equity import BUNDLE
from .run_city_liquidity import MONEY, MONEY_SHA
from .run_city_regime import _verified

PROTOCOL = ROOT / "docs/analysis/six-month/CITY_CROSSCHECK_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ad806f8f26ebe6d9ade40c4beed3d1faa96229b2893b464b2a34b5c08914a992"
BASE = OUTPUT_ROOT / "city-exposure-20261213-v1.json"
BASE_SHA = "9f6a7bd4a91adbb552aa0c07513eaf1af8f3e16e98716ad40b03431d7d67ea4a"


def check_reports(credit: list[dict], money: list[dict]) -> None:
    fields = ("observation_month", "source_url", "snapshot_sha256", "published_at")
    if (
        len(credit) != 202
        or len(money) != 185
        or any(
            c[k] != m[k]
            for c, m in zip(credit[-185:], money, strict=True)
            for k in fields
        )
    ):
        raise ValueError("unmatched PBC reports")


def inputs() -> tuple[dict, Reports, dict, dict]:
    _verified(PROTOCOL, PROTOCOL_SHA)
    base = json.loads(_verified(BASE, BASE_SHA))
    for name, digest in base["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_credit",
        "city_liquidity",
        "city_equity_source",
        "city_crosscheck",
        "run_city_credit",
        "run_city_liquidity",
        "run_city_crosscheck",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    credit = json.loads(_verified(CREDIT, CREDIT_SHA))["sources"]
    prior = json.loads(_verified(MONEY, MONEY_SHA))
    if prior["prior_sha256"] != CREDIT_SHA:
        raise ValueError("changed PBC parent")
    money = prior["sources"]
    check_reports(credit, money)
    quotes, _ = load(BUNDLE)
    first = {
        **base["first_retrieval"],
        "credit": str(min(v[0] for v in schedule(credit, AS_OF, "retrieval").values())),
        "money": str(min(v[0] for v in calendar(money, AS_OF, "retrieval").values())),
        "equity_bundle": str(quotes.taken),
    }
    reports = Reports(
        schedule(credit, AS_OF, "publication_proxy"),
        calendar(money, AS_OF, "publication_proxy"),
        quotes,
    )
    return base, reports, first, code


def build() -> dict:
    base, reports, first, code = inputs()
    proxy: dict[str, dict] = {}
    for name, panel in base["publication_proxy"].items():
        proxy[name] = {}
        for stage, prior in panel.items():
            if base["retrieval"][name][stage] != {
                "windows": [],
                "accuracy": None,
            } or any(w["issued_on"] >= min(first.values()) for w in prior["windows"]):
                raise ValueError("actual-day study needs review")
            proxy[name][stage] = evaluate(prior, stage, reports, name == "primary")
    checks = {k: decision(p, "V", CONTROLS) for k, p in proxy.items()}
    return {
        "kind": "resale_breadth_crosscheck_v1",
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": {
            **base["inputs"],
            BASE.name: BASE_SHA,
            CREDIT.name: CREDIT_SHA,
            MONEY.name: MONEY_SHA,
            (BUNDLE.name + "/index.json"): INDEX_SHA,
        },
        "code_sha256": code,
        "draws": DRAWS,
        "seed": SEED,
        "numpy_version": np.__version__,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "first_retrieval": first,
        "retrieval": base["retrieval"],
        "sensitivity_only": base["sensitivity_only"],
        "publication_proxy": proxy,
        "checks": checks,
        "passed": all(all(checks[k].values()) for k in ("primary", "external")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True)
    path = safe_output(parser.parse_args().output)
    result = build()
    raw = (
        json.dumps(result, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    ).encode()
    with path.open("xb") as out:
        out.write(raw)
    print(path, sha256(raw).hexdigest(), result["passed"], result["checks"])


if __name__ == "__main__":
    main()
