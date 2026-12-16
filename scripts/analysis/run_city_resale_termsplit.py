"""Replay term-specific PBC credit from paired, fingerprinted releases."""

import json
from datetime import datetime
from functools import partial

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from . import run_city_resale_termsplit_source as src
from .city_credit import schedule
from .city_credit_source import _amount
from .city_fold_harness import run
from .city_resale_termsplit import Study
from .market_release_2026 import BEIJING
from .run_city_regime import _verified
from .run_city_resale_loanback import PROTOCOL as PREVIOUS
from .run_city_resale_loanback import PROTOCOL_SHA as PREVIOUS_SHA
from .run_city_resale_stockload import evaluate

PARENT = "city-resale-loanback-20261214-v1.json"
PARENT_SHA = "1b3890d99d2afed8a9e0bba7747b28cfd781eb2283244f84dd4efeeed87c29cd"
SOURCE = "city-resale-termsplit-source-20261214-v1.json"
SOURCE_SHA = "e4b4c8eafec930db3f06cd6975fbb9d213da6b5434e54a919ca4067cac1f666c"
SCRIPT = "scripts/analysis/run_city_resale_termsplit_source.py"


def calendars():
    facts = json.loads(_verified(OUTPUT_ROOT / SOURCE, SOURCE_SHA))
    _verified(ROOT / SCRIPT, facts["script_sha256"])
    _verified(ROOT / PREVIOUS, PREVIOUS_SHA)
    stamp = datetime.fromisoformat(facts["input_available_at"])
    levels = facts["short_flows"]
    rows = src.reports()
    if (
        facts["kind"] != "city_resale_termsplit_source_v1"
        or facts["historical_vintage_verified"] is not False
        or facts["protocol_sha256"] != src.PROTOCOL_SHA
        or facts["parent_sha256"] != src.CREDIT_SHA
        or stamp.tzinfo != BEIJING
        or stamp > datetime.now(BEIJING)
        or list(levels) != [r["observation_month"] for r in rows]
    ):
        raise ValueError("unmatched term receipt")
    short = []
    for r in rows:
        data = levels[r["observation_month"]]
        if data.keys() != r["flows"].keys() or stamp < datetime.fromisoformat(
            r["input_available_at"]
        ):
            raise ValueError("unmatched term periods")
        for v in data.values():
            match = src.AMOUNT.fullmatch(v["text"])
            if not match or _amount(*match.groups()) != v:
                raise ValueError("unmatched short flow")
        short.append({**r, "flows": data, "input_available_at": stamp.isoformat()})
    pair = [schedule(rs, stamp.date(), "publication_proxy") for rs in (rows, short)]
    # A matched comparison cannot exist before both extractions.
    actual = [
        schedule(
            [{**r, "input_available_at": stamp.isoformat()} for r in rs],
            stamp.date(),
            "retrieval",
        )
        for rs in (rows, short)
    ]
    return pair, actual, facts


def build():
    pair, actual, facts = calendars()
    out = evaluate(
        PARENT,
        PARENT_SHA,
        src.PROTOCOL,
        src.PROTOCOL_SHA,
        partial(Study, calendars=pair, retrieval=actual),
        "city_resale_termsplit",
        {"D": "D", "A": "A", "C": "B"},
    )
    out["inputs"][SOURCE] = SOURCE_SHA
    out["sources"].update({src.PROTOCOL: src.PROTOCOL_SHA, PREVIOUS: PREVIOUS_SHA})
    out["code_sha256"][SCRIPT] = facts["script_sha256"]
    stamp = facts["input_available_at"]
    out["terms_extracted"] = stamp
    out["retrieval_term_windows"] = {
        stage: sum(
            ev["retrieved"]
            for ev in result["results"]["joint"]["all"]["audit"]["terms"][
                "ledger"
            ].values()
        )
        for stage, result in out["publication_proxy"].items()
    }
    return out


if __name__ == "__main__":
    run(build)
