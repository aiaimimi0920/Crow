"""Replay local selection separately from retrospective policy bounds."""

from .city_barometer import CITIES_NEW, NEW
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_qcooling import passes
from .city_resale_qinflow import audit, replay, reports_used
from .city_resale_qlocal import PAIRS, ceiling, events, select, shared
from .city_resale_rebase import COHORTS
from .run_city_resale_localbreak import frozen
from .run_city_resale_qinflow import clocks
from .run_city_resale_sizesort import sizes
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-qinflow-20261215-v1.json"
PARENT_SHA = "2bfcc14491510217fde3fc3fcc19c89b461407abace7af7b719cdbea2982ac7d"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_QLOCAL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "e1a14dc4849ef9a9ba405ffe18ecdd8d6c4fbe5d23b4f679ad8e551e537246a9"


def build():
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual retrieval clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    clock, first = clocks(doc)
    groups = [cs for g in COHORTS.values() for cs in g.values()]
    bands = sizes(doc, books)
    results = {s: {"results": {}, "checks": {}} for s in clock}
    combined = {}
    for s, key, rows, _, _ in frozen(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= first[:10]:
            raise ValueError("review retrieval overlap")
        small = key == "market16"
        book, peer = books[small], books[not small]
        early = 19 if key == "primary" else 0
        if [w["origin"] for w in rows[early:]] != list(clock[s]):
            raise ValueError("unmatched common months")
        panel = replay(
            rows[early:],
            book,
            peer,
            bands[small],
            (CITIES_NEW, NEW) if small else groups,
            clock[s],
        )
        ref = doc["publication_proxy"][s]["results"][key]
        if reports_used(panel, clock[s]) != ref["all"]["actions"]:
            raise ValueError("changed E or wider pool")
        seq = []
        for w in rows[:early]:
            cells = {}
            for k, c in w["cities"].items():
                if c["forecast_pct"]["N"] != c["forecast_pct"]["J"]:
                    raise ValueError("early forecast changed")
                cells[k] = project(c, dict.fromkeys("NJEBADP", c["forecast_pct"]["N"]))
            seq.append({**w, "cities": cells})
        seq.extend(select(w, book, peer) for w in panel)
        stats = {}
        for tag, batch in (("all", seq), ("recent", seq[-70:])):
            z = summarize(batch, PAIRS)
            if any(z["scores"][a] != ref[tag]["scores"][a] for a in "NJE"):
                raise ValueError("different frozen controls")
            z["audit"] = {p: audit(batch, *p.split("-")) for p in ("B-J", "B-N")}
            tape = list(events(batch, clock[s]))
            z["diagnostic"] = ceiling(tape)
            if z["diagnostic"]["realized"] != z["pairs"]["B-J"]["net"]:
                raise ValueError("unmatched subset")
            if tag == "all":
                z["outside"] = ceiling(
                    [r for r in tape if r[0][:4] not in ("2014", "2021")]
                )
                combined.setdefault(key, []).extend(tape)
            stats[tag] = z
        results[s]["results"][key] = stats
        core = key in ("primary", "joint")
        results[s]["checks"][key] = passes(stats, "B", core) and (
            not core or stats["all"]["diagnostic"]["selection_gain"] > 0
        )
    if any(len(v["results"]) != 5 for v in results.values()):
        raise ValueError("incomplete panel")
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_qlocal")
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        shared_evidence={k: shared(v) for k, v in combined.items()},
    )
    return out


if __name__ == "__main__":
    run(build)
