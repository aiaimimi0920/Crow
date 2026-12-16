"""Run the price-carry study on the frozen JOINTGUARD clocks."""

from .city_fold_harness import run
from .city_resale_localcarry import evaluate, signals
from .run_city_resale_localbreak import frozen
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-localbreak-20261214-v1.json"
PARENT_SHA = "d27c6dbe46e719b8094420ce29ac96bb8026355882ac836956e2f10b9978e19f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOCALCARRY_PROTOCOL_20261214.md"
PROTOCOL_SHA = "db105f1f3b5fe9c10cd1da7546c2a8a501e51e5adc184bc40ed935e2a20430d8"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    result = {}
    for stage, name, merged, peers, _ in frozen(doc, proxy, markets, books):
        if name == "joint":
            main = signals(peers, books[0])
        info = (
            signals(peers, books[name == "market16"])
            if name.startswith("market")
            else main
        )
        prior = doc["publication_proxy"][stage]["results"][name]
        z = evaluate(merged, peers, info, prior)
        group = result.setdefault(stage, {"results": {}, "checks": {}})
        group["results"][name] = z
        group["checks"][name] = all(z["gates"].values())
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_localcarry"
    )


if __name__ == "__main__":
    run(build)
