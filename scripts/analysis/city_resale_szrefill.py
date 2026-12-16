"""Direct evidence for one formerly index-only Shenzhen observation."""

import csv
from dataclasses import replace
from datetime import date, datetime, timedelta

from src.analysis.six_month.__main__ import ROOT

from .city_fold_harness import project
from .city_registered_volume import SHENZHEN, read
from .city_resale_signedrelease import view
from .run_city_regime import _verified

MANIFEST = "docs/analysis/six-month/CITY_RESALE_SZREFILL_SOURCES_20261215.csv"
DIGEST = "d0bc6fe01872c15eef8a47b579a061c0ac9098ffa9cfbe75525b84e52a7f03d6"
CITY = "深圳"
RULES = "FBST"
PAIRS = tuple(a.lower() + "-" + b for a in RULES for b in (a, "N", "K", "J"))


def evidence(path=None):
    raw = _verified(ROOT / MANIFEST, DIGEST)
    (r,) = csv.DictReader(raw.decode().splitlines(), strict=True)
    (old,) = [q for q in read(SHENZHEN) if q["observation_month"] == r["month"]]
    taken = datetime.fromisoformat(r["acquired"])
    if (
        taken.utcoffset() != timedelta(hours=8)
        or str(taken.date()) <= r["published"]
        or old["verification"] != "indexed"
        or old["url"].replace("http:", "https:") != r["url"]
        or old["units"] != r["units"]
        or old["public_by_day"] != r["published"]
    ):
        raise ValueError("unmatched indexed page")
    if path:
        from bs4 import BeautifulSoup

        html = BeautifulSoup(_verified(path, r["sha256"]), "html.parser")
        text = "".join(html.stripped_strings)
        day = r["published"].replace("-", ".")
        quote = f"2024年9月全市二手房录得{r['units']}套"
        if f"发布时间：{day}" not in text or not any(
            quote in p.text
            and r["definition"] in p.text
            and "并非最终成交过户套数" in p.text
            for p in html.select("p")
        ):
            raise ValueError("different contract definition or day")
    return r


def refill(data, r):
    m = date.fromisoformat(r["month"] + "-01")
    (old,) = data[m]
    if (
        not old.indexed
        or old.units != int(r["units"])
        or str(old.public) != r["published"]
    ):
        raise ValueError("different historical record")
    return {**data, m: [replace(old, indexed=False)]}


def additions(old, new, origins):
    changes = []
    for t in origins:
        for lag in (1, 2):
            a, b = (view(data, t, t, lag) for data in (old, new))
            if a != b:
                if a["status"] == "ok" or b["status"] != "ok" or b["published"] >= t:
                    raise ValueError("unexpected volume transition")
                changes.append(
                    {
                        "origin": t,
                        "lag": lag,
                        "from": a["status"],
                        "net": b["net"],
                        "steady": b["steady"],
                        "public": b["published"],
                    }
                )
    return changes


def combine(before, after):
    rows, log = [], []
    for w, v in zip(before, after, strict=True):
        if (
            w["origin"] != v["origin"]
            or w["issued_on"] != v["issued_on"]
            or w["cities"].keys() != v["cities"].keys()
        ):
            raise ValueError("different issue or panel")
        cells = {}
        for k, c in w["cities"].items():
            f = c["forecast_pct"]
            q = v["cities"][k]["forecast_pct"]
            if any(f[a] != q[a] for a in "NJUK"):
                raise ValueError("changed reference")
            changed = "".join(a for a in RULES if f[a] != q[a])
            if changed:
                if k != CITY:
                    raise ValueError("unrelated change")
                log.append(
                    {
                        "origin": w["origin"],
                        "changed": changed,
                        "truth": c["observed_sign"],
                        "old": {a: f[a] for a in RULES},
                        "new": {a: q[a] for a in RULES},
                    }
                )
            cells[k] = project(
                c,
                {
                    **{a: f[a] for a in RULES + "NJK"},
                    **{a.lower(): q[a] for a in RULES},
                },
            )
        rows.append({**w, "cities": cells})
    return rows, log
