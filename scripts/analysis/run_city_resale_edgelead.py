"""Replay monthly alerts before examining the subsequent N call."""

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_edgelead import PAIRS, audit, replay
from .run_city_resale_localbreak import frozen
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_vetoshare import check, subset

PARENT = "city-resale-vetoshare-20261215-v1.json"
PARENT_SHA = "0d5acb8138585940b90c5343feb32cd906c731eb1f1d8213bbb55aeaee09dea3"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_EDGELEAD_PROTOCOL_20261215.md"
PROTOCOL_SHA = "a7f3852399072935a4827afff4b4672df7b77d7fbae1e0b49c3bde6395d70132"


def subgroup(main, rows):
    seq = subset(main, rows)
    for w in seq:
        if w["origin"] >= main[0]["origin"]:
            break
        for k, c in w["cities"].items():
            f = dict.fromkeys("NJBCFML", c["forecast_pct"]["N"])
            w["cities"][k] = {**project(c, f), "eligible": False}
    return seq


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    records = supplies(doc)
    ids = {
        k: g for g, q in proxy.items() for k in q["initial"]["windows"][-1]["cities"]
    }
    extra = {k: str(i) for i, group in enumerate((CITIES_NEW, NEW)) for k in group}
    results = {s: {"results": {}, "checks": {}} for s in ("initial", "revision")}
    panels = {}
    for s, key, rows, _, _ in frozen(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        if key in ("primary", "external"):
            seq = subgroup(panels[s, "joint"], rows)
        else:
            small = key == "market16"
            seq = replay(
                rows,
                extra if small else ids,
                set(extra.values()) if small else TRAIN,
                records,
            )
        panels[s, key] = seq
    if len(panels) != 10:
        raise ValueError("missing edition")
    for (s, key), seq in panels.items():
        stats = {}
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z = summarize(batch, PAIRS)
            prior = doc["publication_proxy"][s]["results"][key][tag]["scores"]
            if any(z["scores"][arm] != prior[arm] for arm in "NJ"):
                raise ValueError("changed J control")
            z["audit"] = audit(batch)
            if z["audit"]["selection"]["net"] != z["pairs"]["B-J"]["net"]:
                raise ValueError("incomplete alert attribution")
            stats[tag] = z
        results[s]["results"][key] = stats
        results[s]["checks"][key] = check(stats, key in ("joint", "primary"))
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_edgelead"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
