"""Confirm peer leadership under a frozen historical city basket."""

from .city_fold_harness import run
from .city_resale_peakpeer import evaluate
from .run_city_resale_peakcover import study

PARENT = "city-resale-peakcover-20261214-v1.json"
PARENT_SHA = "786ffde4e0de93876a9ccf64f5fd660dfb940fd05a3ad0f4d9e107d1c6951eee"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PEAKPEER_PROTOCOL_20261214.md"
PROTOCOL_SHA = "6818f7733724c4b35ac2fd899c902752f600a57bb89c03147d35c5eb8e644ca0"


def build():
    return study(
        PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA, "city_resale_peakpeer", evaluate
    )


if __name__ == "__main__":
    run(build)
