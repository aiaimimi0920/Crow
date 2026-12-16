"""Compare a fixed local volume rule with the same 175 four-city decisions."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256

import numpy as np

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output
from src.analysis.six_month.contracts import add_months

from .city_beijing_volume import CHECKED, CITY, START, calendar, score, signal
from .city_complement_metrics import improves
from .city_decay_stability import DRAWS, SEED
from .city_equity import compare, intervals
from .city_expectations import stable
from .city_reversal_metrics import paired
from .city_transfer_metrics import CONTROLS
from .run_city_equity import BASE, BASE_SHA
from .run_city_regime import _verified

DOCS = ROOT / "docs/analysis/six-month"
PROTOCOL = DOCS / "CITY_BEIJING_VOLUME_PROTOCOL_20261213.md"
PROTOCOL_SHA = "ed0862dc2c8210a23defc763782fd975bf90c4a0dc35b76f7a76bebcd842cced"
SOURCES = DOCS / "CITY_BEIJING_VOLUME_SOURCES_20261213.csv"
SOURCES_SHA = "34d7c42d7a6a1f733316092da35cd8f2ca1ddf499542d04df9e4ed7b58f7e31b"


def summary(rows: list[dict]) -> dict:
    cells = [c for w in rows for c in w["cities"].values()]
    return {
        "overall": compare(cells),
        "intervals": intervals(rows),
        "by_truth": {
            str(s): paired(
                [c for c in cells if c["observed_sign"] == s], "candidate", "union"
            )
            for s in (-1, 1)
        },
        "exclude_year": {
            y: paired(
                [c for w in rows if w["origin"][:4] != y for c in w["cities"].values()],
                "candidate",
                "union",
            )["net"]
            for y in sorted({w["origin"][:4] for w in rows})
        },
    }


def local(rows: list[dict]) -> dict:
    subset = [
        {**w, "cities": {CITY: w["cities"][CITY]}}
        for w in rows
        if w["origin"] >= str(START)
    ]
    if [w["origin"] for w in subset] != [str(add_months(START, i)) for i in range(66)]:
        raise ValueError("different volume study calendar")
    cs = [w["cities"][CITY] for w in subset]
    return {
        **summary(subset),
        "availability": dict(Counter(w["signal"]["status"] for w in subset)),
        "with_volume": compare(
            [
                w["cities"][CITY]
                for w in subset
                if w["signal"]["status"] in ("high", "middle", "low")
            ]
        ),
        "flips": {
            k: compare([c for c in cs if c["event"] == k]) for k in ("high", "low")
        },
        "missed_upturns": {
            w["origin"]: w["signal"]["status"]
            for w in subset
            if w["cities"][CITY]["forecast_sign"]["union"] < 0
            and w["cities"][CITY]["observed_sign"] > 0
        },
    }


def decision(proxy: dict) -> dict:
    main = proxy["initial"]["beijing"]
    rev = proxy["revision"]["beijing"]["overall"]
    checks = {
        "local": improves(main["overall"], "union"),
        "both_signs": all(
            c["n"] > 0 and c["net"] >= 0 for c in main["by_truth"].values()
        ),
        "exclude_year": min(main["exclude_year"].values()) >= 0,
        "positive_blocks": all(
            main["intervals"][b]["hit_delta_pp"][0] > 0 for b in (12, 24)
        ),
        "revision": (
            stable(rev, "union")
            and rev["candidate"]["balanced"] is not None
            and rev["union"]["balanced"] is not None
            and rev["candidate"]["balanced"] >= rev["union"]["balanced"]
        ),
        **{
            period + "_vs_" + k: improves(proxy["initial"][period]["overall"], k)
            for period in ("all", "recent")
            for k in CONTROLS
        },
    }
    return {"checks": checks, "candidate_passed": all(checks.values())}


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    raw = _verified(SOURCES, SOURCES_SHA)
    public = calendar(raw, "publication_proxy")
    actual = calendar(raw, "retrieval")
    base = json.loads(_verified(BASE, BASE_SHA))
    for name, digest in base["inputs"].items():
        _verified(OUTPUT_ROOT / name, digest)
    code = base["code_sha256"].copy()
    for name, digest in code.items():
        _verified(ROOT / name, digest)
    for module in (
        "city_equity",
        "run_city_equity",
        "city_beijing_volume",
        "run_city_beijing_volume",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    proxy = {}
    for stage in ("initial", "revision"):
        old = base["publication_proxy"]["primary"][stage]["windows"]
        if base["retrieval"]["primary"][stage] != {
            "windows": [],
            "accuracy": None,
        } or any(
            signal(actual, date.fromisoformat(w["issued_on"]))["status"]
            != "unavailable"
            for w in old
        ):
            raise ValueError("changed actual-day coverage")
        rows = [score(w, stage, public) for w in old]
        recent = [w for w in rows if w["origin"][:7] >= "2020-07"]
        if len(rows) != 175 or len(recent) != 70:
            raise ValueError("different four-city sample")
        proxy[stage] = {
            "windows": rows,
            "beijing": local(rows),
            "all": summary(rows),
            "recent": summary(recent),
        }
    return {
        "kind": "public_beijing_residential_volume_v1",
        "documents": {PROTOCOL.name: PROTOCOL_SHA, SOURCES.name: SOURCES_SHA},
        "inputs": {**base["inputs"], BASE.name: BASE_SHA},
        "code_sha256": code,
        "verified_on": str(CHECKED),
        "volume_months": len(public),
        "citations": sum(map(len, public.values())),
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "seed": SEED,
        "draws": DRAWS,
        "numpy_version": np.__version__,
        "retrieval": base["retrieval"]["primary"],
        "publication_proxy": proxy,
        "decision": decision(proxy),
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
