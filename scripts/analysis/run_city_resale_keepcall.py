"""Evaluate true retention versus sign reversal on the same updates."""

from . import city_resale_keepcall as model
from .city_fold_harness import run
from .run_city_resale_churn import compare, reproduce
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-reserve-20261214-v1.json"
PARENT_SHA = "5868fca47428a7a5766ba4380a2a6440a2cab53dcc1272203aa5a36bce308453"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_KEEPCALL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "fb62922753466a78b54df1d068a7e942f035cead2f017846e8b36acb072dad32"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    result = compare(doc, proxy, markets, model, {}, (books, books[::-1]))
    reproduce(
        result["revision"], doc["publication_proxy"]["revision"], {"F": "F", "R": "B"}
    )
    return receipt(
        doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_keepcall"
    )


if __name__ == "__main__":
    run(build)
