"""Fit two rolling Extra Trees students with separate donor and evaluation panels."""

import json
from hashlib import sha256
from importlib.metadata import version

from src.analysis.six_month.__main__ import OUTPUT_ROOT, ROOT

from .city_fold_harness import run
from .city_resale_distill import PARAMS
from .city_resale_distill_score import passes, replay, report
from .run_city_regime import _verified
from .run_city_resale_flatfill import PARENT as SHOCK
from .run_city_resale_flatfill import sources
from .run_city_resale_lowecho import baselines
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-signbound-20261215-v1.json"
PARENT_SHA = "bb7729cc9931a681c8f59270156f4274275a9e5a2e46a381756406b98c0222fc"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_DISTILL_PROTOCOL_20261215.md"
PROTOCOL_SHA = "4ac7cf0cebfd0bda1dcc690f0a2ea1049ca5801512b36db551533de53bf071f0"


def assemble(panels):
    groups = {k: sorted(rows[-1]["cities"]) for k, rows in panels.items()}
    groups["donors"] = sorted(
        set(groups["joint"]).difference(groups["primary"], groups["external"])
    )
    if [
        len(groups[k]) for k in ("primary", "external", "joint", "market16", "donors")
    ] != [4, 12, 52, 16, 36]:
        raise ValueError("unexpected panels")
    base = panels["primary"]
    rows = base[:19]
    for i, (a, b) in enumerate(zip(panels["joint"], panels["market16"], strict=True)):
        for w in (b, base[i + 19], panels["external"][i]):
            if any(
                a[k] != w[k]
                for k in ("origin", "issued_on", "reference_month", "label_ready")
            ):
                raise ValueError("missing paired issue")
        if a["cities"].keys() & b["cities"].keys():
            raise ValueError("overlapping panels")
        rows.append({**a, "cities": a["cities"] | b["cities"]})
    return rows, groups


def build():
    packages = {
        k: version(k)
        for k in ("numpy", "scikit-learn", "scipy", "joblib", "threadpoolctl")
    }
    if packages["scikit-learn"] != "1.8.0":
        raise ValueError("unverified learner version")
    doc, proxy, markets, books = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    module = "scripts/analysis/city_resale_distill_score.py"
    doc["code_sha256"][module] = sha256((ROOT / module).read_bytes()).hexdigest()
    prior = json.loads(_verified(OUTPUT_ROOT / SHOCK, doc["inputs"][SHOCK]))[
        "publication_proxy"
    ]
    cal, _ = sources(doc, books)
    panels: dict[str, dict] = {"initial": {}, "revision": {}}
    for s, key, rows, _ in baselines(doc, proxy, markets, books):
        if key != "market52":
            clock = {
                w["origin"]: w["label_ready"] for w in proxy["primary"][s]["windows"]
            }
            panels[s][key] = [{"label_ready": clock[w["origin"]], **w} for w in rows]
    results: dict[str, dict] = {}
    for s, lag in (("initial", 2), ("revision", 1)):
        rows, groups = assemble(panels[s])
        tape = replay(rows, cal, lag, groups["donors"])
        g = results[s] = {
            "groups": groups,
            "results": {},
            "checks": {},
            "windows": tape,
        }
        for key, pool in groups.items():
            z = report(
                tape if key == "primary" else tape[19:],
                pool,
                prior[s]["results"].get(key),
            )
            g["results"][key] = z
        for a in "HP":
            g["checks"][a] = all(
                passes(g["results"][k], a, k in ("primary", "joint")) for k in panels[s]
            )
    out = receipt(doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_distill")
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        packages=packages,
        params=PARAMS,
        passed=any(all(g["checks"][a] for g in results.values()) for a in "HP"),
    )
    return out


if __name__ == "__main__":
    run(build)
