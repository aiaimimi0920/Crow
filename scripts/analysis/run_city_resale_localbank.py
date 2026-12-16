"""Replay local bank signals on the corrected four-city and external schedules."""

import json
from datetime import date
from hashlib import sha256
from pathlib import Path

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import city_resale_localbank_source as source
from .city_fold_harness import RESALE, run
from .city_resale_localbank import evaluate, gates, replay
from .city_resale_repair import repair
from .run_city_beijing_credit import LOCAL as BJ
from .run_city_regime import _verified
from .run_city_resale_rebase import REPAIR
from .run_city_resale_turn import PARENT, PARENT_SHA
from .run_city_xiamen_credit import LOCAL as XM

WH = "city-resale-localbank-source-20261214-v2.json"
WH_SHA = "3a485d38e20ca7e02c7ab90bc13857eeeb3b142d6e024defd5e8a1f6ba25a348"
PANELS = {"primary": ("北京", "武汉"), "external": ("厦门",)}


def calendar(rows, mode, acquired=None):
    out = {}
    for r in rows:
        day = date.fromisoformat(r["published_at"][:10])
        m = date.fromisoformat(r["observation_month"] + "-01")
        if acquired:
            if "loan_hundredths_yi" not in r:
                continue
            values = r["loan_hundredths_yi"], r["deposit_hundredths_yi"]
            bound = date.fromisoformat(r["public_by"])
        else:
            values = (r["rmb_long_hundredths_yi"],)
            stem = Path(r["attachment_url"]).stem
            if len(stem) == 19 and stem.isdigit():
                bound = date.fromisoformat(stem[:8])
            elif r["observation_month"] <= "2015-06" and stem.startswith("2015%"):
                bound = day
            else:
                raise ValueError("unrecognized bank attachment")
        if mode == "retrieval":
            day = date.fromisoformat((acquired or r["input_available_at"])[:10])
        elif mode == "publication_proxy":
            day = max(day, bound)
        elif mode != "article_only":
            raise ValueError("unknown release clock")
        if m in out or day.replace(day=1) <= m:
            raise ValueError("invalid bank month")
        out[m] = (day, *values)
    return out


def build():
    parent = json.loads(_verified(OUTPUT_ROOT / PARENT, PARENT_SHA))
    wh = json.loads(_verified(OUTPUT_ROOT / WH, WH_SHA))
    if (
        wh["manifest_sha256"] != source.MANIFEST_SHA
        or wh["protocol_sha256"] != source.PROTOCOL_SHA
    ):
        raise ValueError("different transcription or policy")
    files = {
        **parent["sources"],
        **parent["code_sha256"],
        source.PROTOCOL: source.PROTOCOL_SHA,
        source.MANIFEST: source.MANIFEST_SHA,
        "scripts/analysis/city_resale_localbank_source.py": wh["extractor_sha256"],
    }
    for f, h in files.items():
        _verified(ROOT / f, h)
    for name in (
        "city_resale_localbank",
        "run_city_resale_localbank",
        "city_fold_harness",
        "run_city_resale_turn",
    ):
        f = f"scripts/analysis/{name}.py"
        files[f] = sha256((ROOT / f).read_bytes()).hexdigest()
    docs = {}
    for f, h in parent["inputs"].items():
        raw = _verified(OUTPUT_ROOT / f, h)
        if f in (RESALE.name, REPAIR, BJ.name, XM.name):
            docs[f] = json.loads(raw)
    prices = repair(
        {
            date.fromisoformat(r["observation_month"] + "-01"): r
            for r in docs[RESALE.name]["sources"]
        },
        docs[REPAIR]["tables"]["III"]["changes"],
    )
    summary = {}
    checks = {}
    proxy = parent["publication_proxy"]
    for mode in ("retrieval", "publication_proxy", "article_only", "exclude_mismatch"):
        clock = "publication_proxy" if mode == "exclude_mismatch" else mode
        banks = {
            "武汉": calendar(wh["sources"], clock, wh["input_available_at"]),
            "北京": calendar(docs[BJ.name]["sources"], clock),
            "厦门": calendar(docs[XM.name]["sources"], clock),
        }
        if mode == "retrieval":
            first = {k: str(min(r[0] for r in v.values())) for k, v in banks.items()}
            for key in PANELS:
                for stage, group in proxy[key].items():
                    if parent["retrieval"][key][stage]["windows"] or any(
                        w["issued_on"] >= min(first.values()) for w in group["windows"]
                    ):
                        raise ValueError("retrieval replay now required")
            continue
        summary[mode] = {}
        for key, cities in PANELS.items():
            summary[mode][key] = {}
            for stage, group in proxy[key].items():
                rows = replay(
                    group["windows"], prices, banks, mode == "exclude_mismatch"
                )
                panel = evaluate(rows, cities, parent["audit"][stage][key])
                summary[mode][key][stage] = panel
                if mode == "publication_proxy":
                    checks[key + "_" + stage] = gates(panel)
    return {
        "kind": "city_resale_localbank_v1",
        "inputs": {**parent["inputs"], PARENT: PARENT_SHA, WH: WH_SHA},
        "files": files,
        "first_retrieval": first,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "retrieval": {k: parent["retrieval"][k] for k in PANELS},
        "checks": checks,
        "passed": all(all(v.values()) for v in checks.values()),
        **summary,
    }


if __name__ == "__main__":
    run(build)
