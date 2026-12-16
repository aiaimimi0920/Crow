"""Replay the pre-specified fold calibration study."""

from . import city_fold_calibration as model
from .city_fold_harness import build as panel
from .city_fold_harness import run


def build():
    return panel(
        "city-exception-local-20261214-v1.json",
        "e0e7d39964e0f073ca51ccd533f6f9140d1332431639869a5e2f821ba1c9bc47",
        "CITY_FOLD_CALIBRATION_PROTOCOL_20261214.md",
        "2a8eff801b99fce00b48107c66b49c1a34cf8a6d5f4aa731506d0c893d72f9da",
        model,
        ("city_fold_calibration", "run_city_fold_calibration"),
    )


if __name__ == "__main__":
    run(build)
