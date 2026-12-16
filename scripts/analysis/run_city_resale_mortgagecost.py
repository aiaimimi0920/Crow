"""Hold the original scores fixed outside the logged eligibility rows."""

from hashlib import sha256

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import run
from .city_resale_mortgagecost import passes, register, study
from .city_resale_mortgagecost_source import CSV
from .run_city_regime import _verified
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-flatrelay-20261215-v1.json"
PARENT_SHA = "6a5b3be9c3d12c26d26e2d9c905d8e377a44776c8f6e88c683a7689737aaef1c"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_MORTGAGECOST_PROTOCOL_20261215.md"
PROTOCOL_SHA = "dc771da5b2ea02efe175beb386e80b41e63540f826e26558354db9585c10f87e"
SOURCE_SHA = "f6fc6c77ab65f1bd1a0c9dbe256c3acd5cddc8842a1c409d3486589396496215"


def build():
    doc, proxy, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review actual clock")
    cal = register(_verified(CSV, SOURCE_SHA))
    first = min(v["retrieved"] for v in cal.values())
    doc["sources"].update(
        {PROTOCOL: PROTOCOL_SHA, CSV.relative_to(ROOT).as_posix(): SOURCE_SHA}
    )
    module = "scripts/analysis/city_resale_mortgagecost_source.py"
    doc["code_sha256"][module] = sha256((ROOT / module).read_bytes()).hexdigest()
    results: dict[str, dict] = {}
    for s, panel in doc["publication_proxy"].items():
        windows = proxy["primary"][s]["windows"]
        if windows[-1]["issued_on"] >= first[:10]:
            raise ValueError("actual clock overlap")
        g = results[s] = {"checks": {}, "results": {}}
        for key, old in panel["results"].items():
            z = study(old, cal, windows[-70]["origin"])
            g["results"][key] = z
            if key in ("primary", "joint", "external", "market16"):
                g["checks"][key] = passes(z, key in ("primary", "joint"))
    if len(results) != 2 or any(len(g["results"]) != 7 for g in results.values()):
        raise ValueError("missing panel")
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_mortgagecost"
    )
    out.update(
        news_available_at=doc["news_available_at"],
        independent_city_verified=False,
        first_rate_retrieved=first,
        last_rate_retrieved=max(v["retrieved"] for v in cal.values()),
    )
    return out


if __name__ == "__main__":
    run(build)
