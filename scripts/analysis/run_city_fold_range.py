"""Replay the group-excluded price limit and reversal check."""

from . import city_fold_range as model
from .city_fold_harness import build as panel
from .city_fold_harness import run


def build():
    return panel(
        "city-fold-calibration-20261214-v1.json",
        "4b1fc311c3be3fe927e4501be7cac27c75aa775887eaf0b7ba89b2596c44d983",
        "CITY_FOLD_RANGE_PROTOCOL_20261214.md",
        "418d9560e328311e04115f62097028bada308b420a392ee61e91a2291a8dcfa0",
        model,
        ("city_fold_range", "run_city_fold_range"),
    )


if __name__ == "__main__":
    run(build)
