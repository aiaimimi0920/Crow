"""Separate target endpoints at identical published prices."""

from . import city_resale_targetseam as model
from .city_fold_harness import run
from .city_resale_leadgap import calendars
from .run_city_resale_churn import compare
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-shockclock-20261214-v1.json"
PARENT_SHA = "bd156612844e5d33e885ddba218d1e18c9edaff35fbaacdaa4958e171734d710"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_TARGETSEAM_PROTOCOL_20261214.md"
PROTOCOL_SHA = "506f5938f68cda58e8c667f5765bcee655318cf4beff216c22a4e81db43941c5"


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
        "seam": study.attribute(result, books, proxy),
        **receipt(
            doc, result, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_targetseam"
        ),
    }


if __name__ == "__main__":
    run(build)
