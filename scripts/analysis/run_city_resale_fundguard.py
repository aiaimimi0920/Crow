"""Run funding deferral and non-crossing magnitude controls together."""

from . import city_resale_fundguard as model
from .city_fold_harness import run
from .run_city_resale_fundoffset import study

PARENT = "city-resale-fundoffset-20261214-v1.json"
PARENT_SHA = "b1e1a456d4fd2226b5b57dc108b3b7b0501beee57a6775d725600f2fe7ee9fbb"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDGUARD_PROTOCOL_20261214.md"
PROTOCOL_SHA = "ff1e50353cc1c7c343f917241250e4acf7f7226e9841be8235f97d23e1fb6f05"


def build():
    return study(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        model,
        "city_resale_fundguard",
        {k: k for k in "DACY"},
    )


if __name__ == "__main__":
    run(build)
