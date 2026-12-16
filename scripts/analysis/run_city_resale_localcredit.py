"""Audit the local mortgage proxy alongside early contract volume."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_localbreak import signals
from .city_resale_localcredit import evaluate, replay
from .run_city_local_cashflow import SOURCE, SZ
from .run_city_regime import _verified
from .run_city_resale_localbreak import frozen
from .run_city_resale_signeddepth import history
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localcarry-20261214-v1.json"
PARENT_SHA = "bec784976976e5b65143eccd54480d17bcc56b70b76198c93a4feb3cc67fa66e"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALCREDIT_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d65965c3e8cfd4611bb4cdf0f9c8b1b6f50465b37f48aefc71a59719e3dd046a"
EARLY = "city-resale-localbreak-20261214-v1.json"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA

    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))

    actual, _, _, _ = history(doc)
    ref = read(EARLY)["publication_proxy"]
    records = {
        "北京": read(SOURCE.name)["sources"]["北京"],
        "深圳": read(SZ.name)["sources"],
    }
    loans = {
        k: {r["observation_month"]: r for r in rows} for k, rows in records.items()
    }
    if any(len(loans[k]) != len(v) for k, v in records.items()):
        raise ValueError("duplicate monthly reports")
    info = signals(proxy["primary"]["initial"]["windows"], actual, books[0])
    result = {}
    for stage, name, merged, peers, _ in frozen(doc, proxy, markets, books):
        seq = replay(merged, peers, info, actual, loans)
        z = evaluate(seq, ref[stage]["results"][name])
        group = result.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][name] = z
        group["checks"][name] = all(z["gates"].values())
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localcredit"
    )


if __name__ == "__main__":
    run(build)
