"""Compare disjoint voter panels against the previous raw-price control."""

from . import city_resale_reserve as model
from .city_fold_harness import run
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-dualvote-20261214-v1.json"
PARENT_SHA = "efee3d3eec3ca0b882e035ee73e924707f6a2891f6560dc2a00585e4834c7a41"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_RESERVE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "7dd1658b05aaa9ef0574262112355a566703bcc103ccc14e256c213b0aa2fe1a"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {"D": "L"}, (books, books[::-1]))
    return receipt(doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_reserve")


if __name__ == "__main__":
    run(build)
