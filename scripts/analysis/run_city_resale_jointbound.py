"""Audit rounded label sensitivity without changing any forecast or coverage."""

from . import city_resale_jointbound as model
from . import city_resale_keepcall as keep
from .city_fold_harness import CITIES_NEW, NEW, run
from .city_pmi_once import STAGES
from .run_city_cycle_stress import join
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-stride-20261214-v1.json"
PARENT_SHA = "f1985cc09e6a5cace8af818f6b2afb4afb10714e1b7a3d816ca42b00133c7f3f"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_JOINTBOUND_PROTOCOL_20261214.md"
PROTOCOL_SHA = "a77334deb844c9c75ce40950f76d60677ca10c538b301fef4f9ad5654745b0a8"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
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
        rows = keep.replay(
            windows, clock, book, small if name == "market16" else ids, None
        )
        for arm in "BGR":
            changes = model.events(rows, book[1][0], arm)
            for key in (
                ("joint", "primary", "external", "rest") if name == "joint" else (name,)
            ):
                batch = (
                    changes
                    if name == key
                    else [
                        r
                        for r in changes
                        if ids[r["city"]] == key
                        or (
                            key == "rest"
                            and ids[r["city"]] not in ("primary", "external")
                        )
                    ]
                )
                prior = doc["publication_proxy"]["revision"]["groups"][key]
                out = {}
                for period, start in (("all", 0), ("recent", 86)):
                    report = model.summary([r for r in batch if r["i"] >= start])
                    expected = list(prior[period].values())
                    net = sum(g["effects"][arm]["net"] for g in expected)
                    total = sum(
                        g["effects"][arm]["mae_delta_pp"] * g["n"] for g in expected
                    )
                    if (
                        net != report["all"]["net"]
                        or abs(total - report["all"]["sum_error"]) > 1e-8
                    ):
                        raise ValueError("different published effects")
                    out[period] = report
                groups.setdefault(key, {})[arm] = out
    checks = {
        a: all(g[a][p]["strong"] for g in groups.values() for p in ("all", "recent"))
        for a in "BGR"
    }
    checks["parent_accepted"] = doc["passed"]
    out = {"revision": {"groups": groups, "checks": checks}}
    return receipt(doc, out, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_jointbound")


if __name__ == "__main__":
    run(build)
