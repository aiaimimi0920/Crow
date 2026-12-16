"""Replay both frozen confidence panels before selecting an edition."""

from .city_fold_harness import run
from .city_resale_bandchoice import CONTROLS, evaluate, passes
from .city_resale_callpair import TRUST, paired_calls
from .run_city_resale_trail import corrected, receipt

PARENT = TRUST
PARENT_SHA = "fd245babc06a94e280d952e2f7105667529473b862ef3bed985c1168b602fdce"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_BANDCHOICE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "0cc76d9519280be65cc8fc1f92d767d23b5c8ca80bd3334eb3409f68dc7419aa"


def study(parent, digest, protocol, protocol_sha, module, evaluator, key, controls):
    doc, proxy, markets, books = corrected(parent, digest, protocol, protocol_sha)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][protocol] = protocol_sha
    doc["inputs"][parent] = digest
    panels = paired_calls(doc, proxy, markets, books)
    result = {name: evaluator(rows, name, proxy) for name, rows in panels.items()}
    checks = {k: passes(p, key, controls) for k, p in result.items()}
    return receipt(
        doc,
        {"revision": {"results": result, "checks": checks}},
        parent,
        digest,
        protocol_sha,
        module,
    )


def build():
    return study(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        "city_resale_bandchoice",
        lambda rows, *_: evaluate(rows),
        "G",
        CONTROLS,
    )


if __name__ == "__main__":
    run(build)
