"""Attribute calendar advance to pre-target versus already observed price months."""

from .city_barometer import CITIES_NEW, NEW
from .city_fold_harness import run
from .city_pmi_once import STAGES
from .city_resale_interval import study
from .run_city_cycle_stress import join
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-advance-20261214-v1.json"
PARENT_SHA = "007c6bc07c3d065e7929427d8422414e9639d41116ea3c12c34ffea2f0ad7287"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_INTERVAL_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a2cc0c1b53957a4dde502a3c285b6eaf5f61647176072589176e936f3daf9c96"


def build():
    doc, proxy, markets, (cal, ref) = corrected(
        PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA
    )
    seq = {s: proxy["primary"][s]["windows"][-156:] for s in STAGES}
    ids = {
        k: g
        for g, panel in proxy.items()
        for k in panel["initial"]["windows"][-1]["cities"]
    }
    small = {k: str(i) for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    joint = {s: join(proxy, s) for s in STAGES}
    data = {}
    for s in STAGES:
        prior = doc["publication_proxy"][s]
        data[s] = study(s, seq, joint, cal, ids, prior["results"])
        for name, panel in markets.items():
            windows = {z: panel["primary"][z]["windows"] for z in STAGES}
            book, groups = (ref, small) if name == "market16" else (cal, ids)
            expected = {"joint": prior["transfer"][name]}
            data[s][name] = study(s, seq, windows, book, groups, expected)["joint"]
    gates = {s: {"checks": {"eligible_for_prediction": False}} for s in STAGES}
    result = receipt(
        doc, gates, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_interval"
    )
    result["oracle_only"] = data
    result["uses_future_information"] = True
    return result


if __name__ == "__main__":
    run(build)
