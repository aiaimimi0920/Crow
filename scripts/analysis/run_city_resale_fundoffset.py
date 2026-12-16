"""Measure rolling common funding offsets on the corrected panels."""

from . import city_resale_fundoffset as model
from .city_fold_harness import run
from .city_resale_fundrotation import reconcile
from .city_resale_leadgap import calendars
from .run_city_resale_builder import funding
from .run_city_resale_churn import compare
from .run_city_resale_funddiff import load
from .run_city_resale_monthpair import history
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-fundquota-20261214-v1.json"
PARENT_SHA = "71ff8f2f968e2d1b43c3d70b7fdf0bb73d83999c83e53decbe196b8b94bc0c6b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_FUNDOFFSET_PROTOCOL_20261214.md"
PROTOCOL_SHA = "d6b5d4eca3c89498335b28278e4f3e8752e16fc4c24b7099766b3dbf1e4cd53e"


def study(parent, digest, protocol, protocol_sha, module, name, controls):
    doc, proxy, markets, books = corrected(parent, digest, protocol, protocol_sha)
    records = supplies(doc)
    panels, _ = history(doc, books)
    buyer, start = load(doc, records)
    dev, _, stamp = funding(doc, buyer, start)
    result = compare(
        doc,
        proxy,
        markets,
        module,
        controls,
        [(((pair, records), panels), buyer, dev) for pair in calendars(doc, books)],
    )
    reconcile(result)
    out = receipt(doc, result, parent, digest, protocol_sha, name)
    out.update(funds_extracted=start, builder_extracted=stamp)
    return out


def build():
    return study(
        PARENT,
        PARENT_SHA,
        PROTOCOL,
        PROTOCOL_SHA,
        model,
        "city_resale_fundoffset",
        {"D": "D", "A": "A", "C": "C", "Y": "B"},
    )


if __name__ == "__main__":
    run(build)
