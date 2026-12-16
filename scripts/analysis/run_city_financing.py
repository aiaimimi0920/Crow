"""Reproduce the two financing clocks against the locked origin and credit ledgers."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT, safe_output

from .city_breadth_source import BANDS
from .city_calibration_panel import Calendar
from .city_credit import schedule
from .city_decay_stability import DRAWS, SEED
from .city_financing import rate_calendar, replay
from .city_financing_metrics import decision, evaluate
from .city_financing_source import PROTOCOL, PROTOCOL_SHA
from .city_rolling import Clock
from .run_city_calibration import INPUTS
from .run_city_credit import CREDIT, CREDIT_SHA
from .run_city_precision import AS_OF, STAGES
from .run_city_regime import _verified
from .run_city_size_vote import PRIOR, PRIOR_SHA, panels
from .run_city_wuhan_demand import VOTE, VOTE_SHA

RATES = OUTPUT_ROOT / "boc-long-rates-20261212-v1.json"
RATES_SHA = "788dbd560cee9e74b86393b40fabeca2a3e8a984aef94c5b0f450ea2f365c743"
HISTORY = OUTPUT_ROOT / "city-credit-20261212-v1.json"
HISTORY_SHA = "b0b53aaab5a27e01f5d141535f1321511f057e0e5dcf4dcf6629b987cae9bed5"


def build() -> dict:
    _verified(PROTOCOL, PROTOCOL_SHA)
    vote = json.loads(_verified(VOTE, VOTE_SHA))
    prior = json.loads(_verified(PRIOR, PRIOR_SHA))
    rates = json.loads(_verified(RATES, RATES_SHA))
    history = json.loads(_verified(HISTORY, HISTORY_SHA))
    reports = json.loads(_verified(CREDIT, CREDIT_SHA))["sources"]
    if (
        vote["inputs"][PRIOR.name] != PRIOR_SHA
        or history["credit_sha256"] != CREDIT_SHA
        or rates["protocol_sha256"] != PROTOCOL_SHA
    ):
        raise ValueError("unmatched financing snapshots")
    code = {}
    for pinned in (
        vote["code_sha256"],
        history["code_sha256"],
        {"scripts/analysis/city_financing_source.py": rates["extractor_sha256"]},
    ):
        for name, digest in pinned.items():
            _verified(ROOT / name, digest)
            code[name] = digest
    for module in (
        "run_city_financing",
        "city_financing",
        "city_financing_metrics",
        "run_city_precision",
        "market_release_2026",
        "run_city_regime",
        "city_wuhan_demand",
        "run_city_wuhan_demand",
    ):
        name = f"scripts/analysis/{module}.py"
        code[name] = sha256((ROOT / name).read_bytes()).hexdigest()

    data = {}
    hashes = {
        VOTE.name: VOTE_SHA,
        PRIOR.name: PRIOR_SHA,
        RATES.name: RATES_SHA,
        HISTORY.name: HISTORY_SHA,
        CREDIT.name: CREDIT_SHA,
    }
    for k in ("primary", "extra", "early", "recent"):
        path, digest = INPUTS[k]
        if vote["inputs"][path.name] != digest:
            raise ValueError("price snapshot mismatch")
        data[k] = json.loads(_verified(path, digest))["sources"]
        hashes[path.name] = digest

    def study(clock: Clock) -> dict:
        main, bands = panels(data, clock)
        quotes = rate_calendar(rates["sources"], clock, AS_OF)
        credit = schedule(reports, AS_OF, clock)

        def panel(cal: Calendar, ref: dict, aggregate: bool) -> dict:
            out = {}
            n = (175 if aggregate else 140) if clock == "publication_proxy" else 0
            if not n and min(day for day, _ in cal.values()) != AS_OF:
                raise ValueError("expected no mature retrieval origins")
            for stage in STAGES:
                rows = ref[stage]["windows"]
                if len(rows) != n or len({w["origin"] for w in rows}) != n:
                    raise ValueError("changed financing cohort")
                ws = [replay(cal, quotes, credit, w, stage, AS_OF) for w in rows]
                if aggregate:
                    old = history[clock]["aggregate"][stage]["windows"]
                    current = [w for w in ws if w["origin"][:7] >= "2012-01"]
                    if any(
                        (a["issued_on"], a["credit"]) != (b["issued_on"], b["credit"])
                        for a, b in zip(current, old, strict=True)
                    ):
                        raise ValueError("historical credit signals changed")
                report = evaluate(ws, aggregate=aggregate)
                for g in ("all", "recent"):
                    if (
                        report[g]["overall"]["initial"]
                        != ref[stage][g]["overall"]["initial"]
                    ):
                        raise ValueError("changed reference scores")
                out[stage] = report
            return out

        return {
            "aggregate": panel(main, vote[clock], True),
            "sizes": {
                k: panel(bands[k], prior[clock]["sizes"][k], False) for k in BANDS
            },
        }

    current = replay(
        panels(data, "retrieval")[0],
        rate_calendar(rates["sources"], "retrieval", AS_OF),
        schedule(reports, AS_OF, "retrieval"),
        vote["forward"],
        "forward",
        AS_OF,
    )
    if (
        current["credit"] != history["forward"]["credit"]
        or vote["forward"]["clock"] != "retrieval"
    ):
        raise ValueError("different current information")
    proxy = study("publication_proxy")
    return {
        "kind": "four_city_rate_credit_transmission_v1",
        "as_of_beijing_day_end": str(AS_OF),
        "protocol_sha256": PROTOCOL_SHA,
        "inputs": hashes,
        "code_sha256": code,
        "seed": SEED,
        "draws": DRAWS,
        "historical_vintage_verified": False,
        "verified_forecast_accuracy": None,
        "publication_proxy": proxy,
        "retrieval": study("retrieval"),
        "decision": decision(proxy),
        "forward": {**current, "clock": "retrieval", "accuracy": None},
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
