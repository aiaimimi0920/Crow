"""Freeze rolling pressure alerts before scoring future price margins."""

from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_rollmargin import PAIRS, audit, replay
from .run_city_resale_localbreak import frozen
from .run_city_resale_trail import corrected, receipt
from .run_city_resale_vetoshare import check, subset

PARENT = "city-resale-edgelead-20261215-v1.json"
PARENT_SHA = "b59bd2f67d56caeb988ce5a4d835fe1eb74dc0ab3836b8592ca6c746fa635da6"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_ROLLMARGIN_PROTOCOL_20261215.md"
PROTOCOL_SHA = "f2f41be5ba9f896dd453bfe0ddd98ffeb76afdd025ea6516b4f2f440593123e9"


def subgroup(main, rows):
    seq = subset(main, rows)
    for w in seq:
        if w["origin"] >= main[0]["origin"]:
            break
        for k, c in w["cities"].items():
            f = dict.fromkeys("NJBRPHL", c["forecast_pct"]["N"])
            w["cities"][k] = {**project(c, f), "eligible": False}
    return seq


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    results = {s: {"results": {}, "checks": {}} for s in ("initial", "revision")}
    panels = {}
    for s, key, rows, _, _ in frozen(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        if key in ("primary", "external"):
            seq = subgroup(panels[s, "joint"], rows)
        else:
            seq = replay(rows, books[key == "market16"])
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
            z["audit"] = audit(batch, books[key == "market16"])
            stats[tag] = z
        results[s]["results"][key] = stats
        results[s]["checks"][key] = check(stats, key in ("joint", "primary"))
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_rollmargin"
    )
    out.update(
        news_available_at=doc["news_available_at"], independent_city_verified=False
    )
    return out


if __name__ == "__main__":
    run(build)
