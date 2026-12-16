"""Check attainable upper bounds, not deployable accuracy."""

from . import city_resale_pathbound as bound
from .city_fold_harness import run
from .city_resale_origintrace import clean
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_pathnews import PARENT as FLOW
from .run_city_resale_pathnews import PARENT_SHA as FLOW_SHA
from .run_city_resale_pathrank import NAMES
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathnews-20261216-v1.json"
PARENT_SHA = "e9304e1bec8b4b77b60b981e1c51e90995a1e210fdaab75b3053e18efddfa4e3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHBOUND_PROTOCOL_20261216.md"
PROTOCOL_SHA = "57e46f8ce9565537e21f1c4c9f8b50b3c31f4900fd300227552f9d66c13104f5"


def collect(seq, old, new, keys):
    rows = []
    for i, (w, a, b) in enumerate(zip(seq, old, new, strict=True)):
        if not (w["origin"] == a["origin"] == b["origin"]) or (
            a["rows"].keys() != b["rows"].keys() or a["last"] != b["last"]
        ):
            raise ValueError("mismatched predictions")
        for k in keys:
            if k not in a["rows"]:
                continue
            f, n = a["rows"][k], b["rows"][k]
            c = w["cities"][k]
            h = c["forecast_sign"]["A"]
            if not h or f[3] != n[3]:
                raise ValueError("different control")
            rows.append(
                {
                    "i": i,
                    "city": k,
                    "h": h,
                    "net": -h * c["observed_sign"],
                    "B": f[3],
                    "F": f[-1],
                    "N": n[-1],
                }
            )
    return rows


def study(rows):
    proofs = {
        key: bound.partition(rows, key, ())
        for key in ("B", "F", "N", "BF", "BN", "FN", "BFN")
    }
    proofs["side"] = bound.partition(rows, "BFN", ("h",))
    proofs["local"] = bound.partition(rows, "BFN", ("city", "h"))
    return {
        "n": len(rows),
        "errors": sum(r["net"] == 1 for r in rows),
        "proofs": proofs,
    }


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if doc["inputs"][FLOW] != FLOW_SHA or tuple(doc["score_order"]) != NAMES:
        raise ValueError("different scores")
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    panel = read(doc, PANEL)
    flow = read(doc, FLOW)
    results = {}
    for stage, g in panel.items():
        z = results[stage] = {"checks": {"predictive": False}, "bounds": {}}
        seq = g["windows"]
        old = flow[stage]["forecasts"]
        new = doc["publication_proxy"][stage]["forecasts"]
        for name in ("primary", "external", "other48", "market16"):
            rows = collect(seq, old, new, g["groups"][name])
            strict = []
            for r in rows:
                t = seq[r["i"]]["origin"]
                if clean(t) and not "2018-08" <= t[:7] <= "2021-05":
                    strict.append(r)
            z["bounds"][name] = {
                "all": study(rows),
                "recent": study([r for r in rows if r["i"] >= len(seq) - 70]),
                "strict": study(strict),
            }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathbound"
    )
    out.update(independent_city_verified=False, post_hoc=True, oracle_only=True)
    return out


if __name__ == "__main__":
    run(build)
