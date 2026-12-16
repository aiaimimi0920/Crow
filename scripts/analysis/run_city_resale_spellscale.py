"""Paired magnitude and direction tests for geographically disjoint analogues."""

from .city_deed_limit import TRAIN
from .city_fold_harness import CITIES_NEW, NEW, run
from .city_paired_study import summarize
from .city_resale_spellscale import PAIRS, replay, stress, subset
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-spellmatch-20261215-v1.json"
PARENT_SHA = "e41e9bf5e53a5ae4688c90066839275f16503d26140116a2436640b348c76543"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_SPELLSCALE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "3f116a9091b3197464fac0c3bfd54c417ce46231cffbd68013c06221d5b15110"


def study(seq, prior):
    z = {}
    for tag, n in (("all", len(seq)), ("recent", 70)):
        panel = seq[-n:]
        a = z[tag] = summarize(panel, PAIRS)
        if any(a["scores"][k] != prior[tag]["scores"][k] for k in "LBNJK"):
            raise ValueError("different baseline")
        cells = [c for w in panel for c in w["cities"].values()]
        matched = sum(c["scale"] is not None for c in cells)
        if matched != prior[tag]["spell"]["matched"]:
            raise ValueError("different analogue coverage")
        a["matched"] = matched
        a["shrunk"] = sum(
            abs(c["forecast_pct"]["P"]) < abs(c["forecast_pct"]["L"]) for c in cells
        )
        a["larger"] = sum(
            abs(c["forecast_pct"]["P"]) > abs(c["forecast_pct"]["L"]) for c in cells
        )
        if a["scores"]["P"]["hits"] != a["scores"]["L"]["hits"] or any(
            c["forecast_sign"]["P"] != c["forecast_sign"]["L"] for c in cells
        ):
            raise ValueError("calibration changed direction")
    st = z["stress"] = stress(seq)
    z["passes"] = (
        all(z[k]["pairs"]["P-L"]["mae_delta_pp"] < 0 for k in ("all", "recent"))
        and max(
            st["phases"] + [st[k] for k in ("drop_two", "outside", "without_bj_sz")]
        )
        < 0
        and all(v["P-L"]["mae_delta_pp"][1] < 0 for v in z["all"]["intervals"].values())
    )
    return z


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {}
    index = {}
    for s, key, rows, cal in baselines(doc, proxy, markets, books):
        if key in ("primary", "external"):
            seq = subset(rows, index[s])
        else:
            ids = {
                k: name
                for name, p in proxy.items()
                for k in p[s]["windows"][-1]["cities"]
            }
            train = TRAIN
            if key == "market16":
                ids = {k: i for i, names in enumerate((CITIES_NEW, NEW)) for k in names}
                train = set(ids.values())
            seq = replay(rows, cal, ids, train)
            if key == "joint":
                index[s] = {w["origin"]: w for w in seq}
        z = study(seq, doc["publication_proxy"][s]["results"][key])
        g = results.setdefault(s, {"results": {}, "checks": {}})
        g["results"][key] = z
        if key in ("joint", "primary"):
            g["checks"][key] = z["passes"]
        if key in ("external", "market16"):
            g["checks"][key] = z["all"]["pairs"]["P-L"]["mae_delta_pp"] < 0
    if len(results) != 2 or any(len(g["results"]) != 5 for g in results.values()):
        raise ValueError("missing panels")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_spellscale"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
