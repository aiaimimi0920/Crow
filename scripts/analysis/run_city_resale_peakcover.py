"""Tests of price persistence on the original issue clocks."""

import json

from src.analysis.six_month.__main__ import OUTPUT_ROOT

from .city_fold_harness import run
from .city_resale_localcarry import signals
from .city_resale_localstride import restore
from .city_resale_peakcover import evaluate, replay
from .run_city_regime import _verified
from .run_city_resale_localbreak import frozen
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localstride-20261214-v1.json"
PARENT_SHA = "c5fcedd10228adff6371af510341a6c18d41039f9b9435bb1d5b12676a76d00a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEAKCOVER_PROTOCOL_20261214.md"
PROTOCOL_SHA = "2819406a328eff959b6c58ce0bcb0bc0a1913495815741c378fff91bfcc36ddb"
CREDIT = "city-resale-localcredit-20261214-v1.json"
CARRY = "city-resale-localcarry-20261214-v1.json"


def panels(doc, proxy, markets, books):
    def read(name):
        return json.loads(_verified(OUTPUT_ROOT / name, doc["inputs"][name]))[
            "publication_proxy"
        ]

    credit = read(CREDIT)
    pressure = read(CARRY)
    for stage, name, merged, peers, _ in frozen(doc, proxy, markets, books):
        cal = books[name == "market16"]
        if name == "joint":
            main = signals(peers, cal)
        carry = signals(peers, cal) if name.startswith("market") else main
        prior = credit[stage]["results"][name]
        rows = restore(merged, peers, prior["all"]["audit"]["calls"])
        orig = pressure[stage]["results"][name]["all"]["audit"]["calls"]
        yield stage, name, replay(rows, cal, carry, orig), cal, peers


def study(parent, digest, protocol, protocol_sha, name, analyze):
    doc, proxy, markets, books = corrected(parent, digest, protocol, protocol_sha)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][protocol] = protocol_sha
    results = {}
    for stage, key, rows, cal, peers in panels(doc, proxy, markets, books):
        prior = doc["publication_proxy"][stage]["results"][key]
        z = analyze(rows, prior, cal, peers)
        group = results.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][key] = z
        group["checks"][key] = all(z["gates"].values())
    return receipt(doc, results, parent, digest, protocol_sha, name)


def build():
    return study(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        "city_resale_peakcover",
        lambda rows, prior, cal, peers: evaluate(rows, prior),
    )


if __name__ == "__main__":
    run(build)
