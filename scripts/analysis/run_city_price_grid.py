"""Replay the released-index grid under a conditional rounding model."""

from . import city_price_grid as model
from .city_fold_harness import build as panel
from .city_fold_harness import run


def build():
    return panel(
        "city-fold-range-20261214-v1.json",
        "da15ca770fa49af583f8da369e40874e4dd635761982ea0868d80040ebbe28c6",
        "CITY_PRICE_GRID_PROTOCOL_20261214.md",
        "66e1e97ecf8737a89fc8c5cb44965e83f6099348c1607b637a8e2acbc63cf0b0",
        model,
        ("city_price_grid", "run_city_price_grid"),
    )


if __name__ == "__main__":
    run(build)
