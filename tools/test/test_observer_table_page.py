from datetime import datetime

from sqlalchemy import event, select

from src import collection_observer_queries as queries
from src.storage.models import CollectionSeedItem as Item
from tools.test.seed_queue_repository_test_context import _ensure_nansha_job, _make_repo, _upsert_sample_seed


def test_table_paginates_across_tied_status_buckets_without_count_or_artifacts(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _ensure_nansha_job(repo)
    for key in ("a", "b", "c", "d", "e"):
        _upsert_sample_seed(repo, key)
    with repo.session_factory.begin() as s:
        for item, status in zip(s.scalars(select(Item).order_by(Item.item_id)), (
                "analysis_failed", "raw_detail_captured", "analysis_blocked", "analysis_in_progress", "detail_completed")):
            item.status = status
            item.last_seen_at = item.first_seen_at = datetime(2026, 10, 1)
            if item.item_id == "a":
                item.source_payload = {"list_location_code": "440115", "extra": "not for table"}
    legacy = repo.collection_observer_items(stage="details")
    assert legacy["total"] == 4
    expected = [r["item_id"] for r in legacy["items"]]
    monkeypatch.setattr(repo, "_seed_artifacts_from_row", lambda *_: (_ for _ in ()).throw(AssertionError("filesystem probe")))
    statements = []
    event.listen(repo.engine, "before_cursor_execute", lambda _c, _cu, sql, *_: statements.append(sql))

    def page(offset, code=""):
        return queries.items({"view": ["table"], "stage": ["details"], "limit": ["2"], "offset": [str(offset)],
                              "location_code": [code]}, repository=repo)

    for code in ("", "440115"):
        first, second, empty = (page(i, code) for i in (0, 2, 4))
        assert [x["item_id"] for p in (first, second) for x in p["items"]] == expected
        assert [p["has_more"] for p in (first, second, empty)] == [True, False, False]
        assert all("total" not in p for p in (first, second, empty))
        assert first["items"][0]["latest_occurrence"]["district"] == "南沙区"
        assert not first["items"][0]["source_payload"].get("extra")
        assert empty["items"] == []
    assert page(0, "missing")["items"] == []
    assert not any("count(" in s.lower() for s in statements)


def test_preview_only_reads_the_artifact_the_view_needs(tmp_path, monkeypatch):
    repo = _make_repo(tmp_path)
    _ensure_nansha_job(repo)
    _upsert_sample_seed(repo, "one")
    with repo.session_factory.begin() as session:
        row = session.get(Item, "one")
        row.source_payload = {"_analysis_attempt_count": 3, "_raw_detail_artifacts": {
            "detail_html_path": "detail.html", "description_json_path": "desc.json", "final_json_path": "final.json"}}
    reads = []
    monkeypatch.setattr(repo, "_read_collection_artifact", lambda path, **_: reads.append(path) or {"path": path, "json": {"id": 1}})
    monkeypatch.setattr(repo, "get_flat_item", lambda *_: (_ for _ in ()).throw(AssertionError("unnecessary flat lookup")))
    def preview(view):
        return queries.item({"item_id": ["one"], "view": [view]}, repository=repo)
    assert set(preview("details")["artifacts"]) == {"detail_html"}
    assert reads == ["detail.html"]
    monkeypatch.setattr(repo, "get_flat_item", lambda *_: {"id": "one"})
    analysis = preview("analysis")
    assert analysis["flat_item"] == {"id": "one"}
    assert analysis["item"]["source_payload"]["_analysis_attempt_count"] == 3
    assert reads == ["detail.html"]
    monkeypatch.setattr(repo, "get_flat_item", lambda *_: None)
    assert preview("analysis")["artifacts"]["final_json"]["json"] == {"id": 1}
    assert reads == ["detail.html", "final.json"]
