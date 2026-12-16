"""Check the frozen same-target update policy against its paired controls."""

from .city_fold_harness import run
from .city_resale_loanback import Study
from .run_city_resale_stockload import evaluate

PARENT = "city-resale-stockload-20261214-v1.json"
PARENT_SHA = "5e72c99a064f0f5e9c8c7820926277eda032073cdc4baecd6ac21ab1274d1d5f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_LOANBACK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6e7b46c18e840716c9c5127cb208acf4a39b62cf828ab6f569c21352d84ad5e7"


def build():
    return evaluate(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        Study,
        "city_resale_loanback",
        {"A": "A", "D": "D", "C": "B"},
    )


if __name__ == "__main__":
    run(build)
