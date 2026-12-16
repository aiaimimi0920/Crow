"""Evaluate sequential decision handoffs, isolating the unavailable date comparison."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from . import city_resale_handoff as handoff
from .city_fold_harness import evaluate, run
from .city_pmi_once import STAGES
from .run_city_cycle_stress import join
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-advance-20261214-v1.json"
PARENT_SHA = "007c6bc07c3d065e7929427d8422414e9639d41116ea3c12c34ffea2f0ad7287"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_HANDOFF_PROTOCOL_20261214.md"
PROTOCOL_SHA = "db5ae3fe7b5721534b61424f806f9b569ec86fa9768e119ed455349ccf66d4f4"
AUDIT = "city-resale-interval-20261214-v1.json"
AUDIT_SHA = "e49ac65a7727c5441730440355268039476c26f25be8bf112d9a96cd1fefa23d"


class Study:
    ARMS = handoff.ARMS
    PAIRS = handoff.PAIRS
    audit = staticmethod(handoff.audit)
    extra_checks = staticmethod(handoff.extra_checks)

    @staticmethod
    def replay(windows, clock, book, ids, train):
        stage, seq, prior = book
        panel = "simple" if windows is prior["current"] else "joint"
        return handoff.replay(windows, clock, (stage, seq, prior[panel]), ids, train)


def build():
    doc, proxy, markets, (cal, _) = corrected(
        PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA
    )
    seq = {s: proxy["primary"][s]["windows"][-156:] for s in STAGES}
    joint = {s: join(proxy, s) for s in STAGES}
    ids = {
        k: g
        for g, panel in proxy.items()
        for k in panel["initial"]["windows"][-1]["cities"]
    }
    results = {}
    for stage in STAGES:
        other = "revision" if stage == "initial" else "initial"
        books = [
            (
                stage,
                seq,
                {
                    "joint": joint[other],
                    "simple": markets[k]["primary"][other]["windows"],
                    "current": markets[k]["primary"][stage]["windows"],
                },
            )
            for k in ("market52", "market16")
        ]
        result = evaluate(
            stage, proxy, markets, books, doc["publication_proxy"][stage], Study
        )
        if stage == "initial" and any(
            v["all"]["audit"]["switches"] for v in result["transfer"].values()
        ):
            raise ValueError("same-price simple forecasts disagree")
        results[stage] = result
    metrics = handoff.endpoints(
        joint, {w["origin"]: w for w in seq["initial"]}, cal, ids
    )
    old = json.loads(_verified(OUTPUT_ROOT / AUDIT, AUDIT_SHA))
    full = metrics["all"]
    if (
        any(
            full["net"][0] != r["joint"]["full"]["second_first"]["net"]
            for r in old["oracle_only"].values()
        )
        or full["net"][-1]
        != -results["initial"]["results"]["joint"]["all"]["pairs"]["D-N"]["net"]
    ):
        raise ValueError("unmatched endpoint effects")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_handoff")
    out["inputs"][AUDIT] = AUDIT_SHA
    out["diagnostic_only"] = metrics
    return out


if __name__ == "__main__":
    run(build)
