"""Rescore frozen switches on all six disjoint half-year schedules."""

from . import city_resale_keepcall as model
from . import city_resale_stride as stride
from .city_fold_harness import CITIES_NEW, NEW, run
from .city_pmi_once import STAGES
from .run_city_cycle_stress import join
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-keepcall-20261214-v1.json"
PARENT_SHA = "63f8e2b54240140746deb3b3ef79dddfaaae986e68b413ee44bb1abc643921df"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_STRIDE_PROTOCOL_20261214.md"
PROTOCOL_SHA = "5a03cc397e396cb99104cba7adb4e5e24d4303dd4630b5fcb4a8077e4b14fb70"


def replay(proxy, markets, books):
    seq = {s: proxy["primary"][s]["windows"][-156:] for s in STAGES}
    clock = {w["origin"]: w for w in seq["revision"]}
    ids = {
        k: name
        for name, p in proxy.items()
        for k in p["revision"]["windows"][-1]["cities"]
    }
    small = {k: str(i) for i, keys in enumerate((CITIES_NEW, NEW)) for k in keys}
    old = join(proxy, "initial")
    groups = {}
    for name in ("joint", "market52", "market16"):
        panel = markets["market16" if name == "market16" else "market52"]["primary"]
        current = panel["revision"]["windows"]
        prev = {"joint": old, "simple": panel["initial"]["windows"], "current": current}
        windows = join(proxy, "revision") if name == "joint" else current
        book = (("revision", seq, prev), books[::-1] if name == "market16" else books)
        rows = model.replay(
            windows, clock, book, small if name == "market16" else ids, None
        )
        groups[name] = stride.grids(rows)
        if name == "joint":
            for group in ("primary", "external", "rest"):
                subset = [
                    {
                        "origin": w["origin"],
                        "cities": {
                            k: c
                            for k, c in w["cities"].items()
                            if (ids[k] if ids[k] in ("primary", "external") else "rest")
                            == group
                        },
                    }
                    for w in rows
                ]
                groups[group] = stride.grids(subset)
    stride.reconcile(groups)
    return groups


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    groups = replay(proxy, markets, books)
    prior = doc["publication_proxy"]["revision"]
    controls = prior["results"] | prior["transfer"]
    early = [
        c
        for w in proxy["primary"]["revision"]["windows"][:19]
        for c in w["cities"].values()
    ]
    for k, g in controls.items():
        for arm in stride.ARMS:
            expected = g["all"]["scores"][arm]
            n = groups[k]["full"]["n"]
            real = groups[k]["full"]["scores"][arm]
            leading = early if k == "primary" else []
            if (
                real["hits"] + sum(stride.hit(c, "N") for c in leading)
                != expected["hits"]
                or real["directional_n"]
                + sum(bool(c["forecast_sign"]["N"]) for c in leading)
                != expected["directional_n"]
            ):
                raise ValueError("different annual calls")
            error = sum(
                abs(c["forecast_pct"]["N"] - c["observed_pct"]) for c in leading
            )
            if (
                abs(
                    error + n * real["mae_pp"] - (n + len(leading)) * expected["mae_pp"]
                )
                > 1e-8
            ):
                raise ValueError("different annual errors")
    checks = {
        a: all(g["all_stable"][a] and g["recent_stable"][a] for g in groups.values())
        for a in stride.DIRECTIONS
    }
    checks["parent_accepted"] = doc["passed"]
    out = {"revision": {"groups": groups, "checks": checks}}
    return receipt(doc, out, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_stride")


if __name__ == "__main__":
    run(build)
