from sqlalchemy import event

from src import collection_observer_queries as queries
from tools.test.seed_queue_repository_test_context import _ensure_nansha_job, _make_repo


def test_catalog_matches_region_selection_without_scanning_progress_or_items(tmp_path):
    repo = _make_repo(tmp_path)
    _ensure_nansha_job(repo)
    for stage in ("links", "details", "analysis"):
        full = queries.regions({"stage": [stage]}, repository=repo)
        statements = []

        def capture(_, __, sql, *args):
            statements.append(sql.lower())

        event.listen(repo.engine, "before_cursor_execute", capture)
        try:
            catalog = queries.regions({"stage": [stage], "view": ["catalog"]}, repository=repo)
        finally:
            event.remove(repo.engine, "before_cursor_execute", capture)
        assert catalog["view"] == "catalog"
        assert catalog["regions"] == [
            {key: row[key] for key in ("location_code", "province", "city", "district", "label")}
            for row in full["regions"]
        ]
        assert catalog["regions"] and not any(
            name in s for s in statements for name in ("fapai_seed_scan_progress", "fapai_seed_item", "fapai_seed_occurrence")
        )
