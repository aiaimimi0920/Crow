"""Run frozen J attribution and cross-group veto transfer."""

from .city_barometer import CITIES_NEW, NEW
from .city_deed_limit import TRAIN
from .city_fold_harness import project, run
from .city_paired_study import summarize
from .city_resale_vetoshare import PAIRS, audit, quotes, replay
from .run_city_resale_localbreak import frozen
from .run_city_resale_pipeline import supplies
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-robustgain-20261215-v1.json"
PARENT_SHA = "ab280578e672cac181f52a7775db8e05597103833e90a28821312bebca4ee34b"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_VETOSHARE_PROTOCOL_20261215.md"
PROTOCOL_SHA = "1ed34ecaf7ada21365b99068289e47a389f3b862c2f902ba22c8b16e2e76c6b9"


def subset(main, rows):
    index = {w["origin"]: w for w in main}
    out = []
    for w in rows:
        cells = {}
        for k, c in w["cities"].items():
            if w["origin"] not in index:
                if (
                    w["origin"] >= main[0]["origin"]
                    or c["forecast_pct"]["J"] != c["forecast_pct"]["N"]
                ):
                    raise ValueError("missing main forecast")
                cells[k] = {
                    **project(c, dict.fromkeys("NJBHPR", c["forecast_pct"]["N"])),
                    "path": [],
                    "switch": 0,
                }
                continue
            ref = index[w["origin"]]
            x = ref["cities"][k]
            if (
                w["issued_on"] != ref["issued_on"]
                or c["observed_pct"] != x["observed_pct"]
                or any(c["forecast_pct"][a] != x["forecast_pct"][a] for a in "NJ")
            ):
                raise ValueError("different subgroup")
            cells[k] = x
        out.append({**w, "cities": cells})
    return out


def check(item, core):
    for period in ("all", "recent") if core else ("all",):
        z = item[period]
        for p in ("B-J", "B-N"):
            v = z["pairs"][p]
            if v["net"] < 0 or v["mae_delta_pp"] > 0:
                return False
            if core and (
                not v["net"]
                or v["mae_delta_pp"] >= 0
                or any(
                    block[p]["hit_delta_pp"][0] <= 0 or block[p]["mae_delta_pp"][1] >= 0
                    for block in z["intervals"].values()
                )
            ):
                return False
            if (
                core
                and period == "all"
                and z["audit"]["steps"].get(p, {}).get("omit_year", 0) <= 0
            ):
                return False
    return True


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
    pending = {}
    main = {}
    unique = {}
    for stage, name, rows, _, raw in frozen(doc, proxy, markets, books):
        if rows[-1]["issued_on"] >= doc["news_available_at"][:10]:
            raise ValueError("review retrieval overlap")
        if stage == "initial":
            pending[name] = (rows, raw)
            continue
        panel = {"initial": pending.pop(name), "revision": (rows, raw)}
        if name in ("primary", "external"):
            seq = {s: subset(main[s], v[0]) for s, v in panel.items()}
        else:
            small = name == "market16"
            seq = replay(
                panel,
                extra if small else ids,
                set(extra.values()) if small else TRAIN,
                records,
            )
            if name == "joint":
                main = seq
        unique[name] = quotes(seq)
        for s, series in seq.items():
            z = {}
            for tag, batch in (("all", series), ("recent", series[-70:])):
                item = summarize(batch, PAIRS)
                ref = doc["publication_proxy"][s]["results"][name][tag]["scores"]
                if any(item["scores"][a] != ref[a] for a in "NJ"):
                    raise ValueError("different J control")
                item["audit"] = audit(batch)
                for pair, v in item["audit"]["matched"].items():
                    if v["net"] + v["other_net"] != item["pairs"][pair]["net"]:
                        raise ValueError("incomplete pool")
                z[tag] = item
            results[s]["results"][name] = z
            results[s]["checks"][name] = check(z, name in ("primary", "joint"))
    if pending or len(unique) != 5:
        raise ValueError("unpaired editions")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_vetoshare"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        unique_quotes=unique,
    )
    return out


if __name__ == "__main__":
    run(build)
