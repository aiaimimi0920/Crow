"""Reconcile pair choices at identical published prices."""

from . import city_resale_shockclock as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shockbreadth-20261214-v1.json"
PARENT_SHA = "983ae324e25e2391b4ade182b706c77594e0602fb84fb60d8ee4114cf8cca61a"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SHOCKCLOCK_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d54d641ea022c26362bf9cd10a8856e33c6556a4dff858cf535e1193c4e469b3"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    study = model.Study()
    result = compare(
        doc,
        proxy,
        markets,
        study,
        {k: k for k in study.ARMS if k != "N"},
        calendars(doc, books),
    )
    return {
        "clock_attribution": study.audit_clocks(result),
        **receipt(
            doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_shockclock"
        ),
    }


if __name__ == "__main__":
    run(build)
