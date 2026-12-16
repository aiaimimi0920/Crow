"""Check if turnover still identifies timing after conditioning on city totals."""

from .city_fold_harness import run
from .city_resale_pathmargin import study
from .run_city_resale_origintrace import PANEL, read
from .run_city_resale_pathdip import PARENT as VOLUME
from .run_city_resale_trail import corrected, receipt

PARENT = "city-resale-pathdip-20261216-v1.json"
PARENT_SHA = "36b04cc86a33405096d0f3e398fc72c9196b8f54609e9be2d6892f490bfc3b65"
PROTOCOL = "docs/analysis/six-month/CITY_RESALE_PATHMARGIN_PROTOCOL_20261216.md"
PROTOCOL_SHA = "0d9650aab13243142dcf9e71c99fcb52aa77570b0209465dc634fd5409e4151d"


def audit(g, prior, tables, name, keys, kind):
    blocks = []
    phases = [[] for _ in range(6)]
    for w, tab in zip(g["windows"], tables, strict=True):
        t = w["origin"]
        if tab["origin"] != t:
            raise ValueError("wrong edition")
        if tab["kind"] != kind:
            continue
        subset = {
            k: (w["cities"][k]["observed_sign"] == 1, flags)
            for k, (_, _, flags) in prior["dips"].get(t, {}).items()
            if k in keys
        }
        if subset:
            blocks.append(subset)
            phases[(int(t[5:7]) - 1) % 6].append(subset)
    ref = prior["selection"][name][kind]
    month = study(blocks, False)
    if len(blocks) != ref["months"] or sum(map(len, blocks)) != ref["n"]:
        raise ValueError("different coverage")
    for a, v in month["arms"].items():
        target = ref["arms"][a]
        if (
            v["actual"] != target["caught"]
            or abs(v["expected"] - target["matched"]) > 1e-10
            or (blocks and abs(v["tail"] - target["tail"]) > 1e-10)
        ):
            raise ValueError("different month control")
    if not blocks:
        return None
    return {
        "month": month,
        "both": study(blocks, True),
        "spaced": [study(batch, True) if batch else None for batch in phases],
    }


def build():
    doc, _, _, _ = corrected(PARENT, PARENT_SHA, PROTOCOL, PROTOCOL_SHA)
    doc["sources"][PROTOCOL] = PROTOCOL_SHA
    if any(v["windows"] for g in doc["retrieval"].values() for v in g.values()):
        raise ValueError("review retrieval clock")
    panel, volume = [read(doc, f) for f in (PANEL, VOLUME)]
    results = {}
    for stage, g in panel.items():
        prior = doc["publication_proxy"][stage]
        groups = g["groups"]
        members = {k: groups[k] for k in ("primary", "joint", "market16")}
        members["combined"] = groups["joint"] + groups["market16"]
        tables = volume[stage]["tables"]
        results[stage] = {
            "checks": {"predictive": False},
            "margin": {
                name: {
                    kind: audit(g, prior, tables, name, keys, kind)
                    for kind in ("weekly", "monthly")
                }
                for name, keys in members.items()
            },
        }
    out = receipt(
        doc, results, PARENT, PARENT_SHA, PROTOCOL_SHA, "city_resale_pathmargin"
    )
    out.update({k: v for k, v in doc.items() if k.endswith("_available_at")})
    out.update(
        independent_city_verified=False,
        post_hoc=True,
        diagnostic_only=True,
        earliest_volume_pdf=doc["earliest_volume_pdf"],
    )
    return out


if __name__ == "__main__":
    run(build)
