"""Started scan groups close while old deep/unstarted work remains eligible."""

from datetime import timedelta

import pytest
from sqlalchemy import insert, select

from src.collection.seed_scan_policy import GenericSeedScanPolicy
from src.storage import seed_scan_candidates
from src.storage.models import CollectionSeedScanJob as Job
from src.storage.models import CollectionSeedScanProgress as Page
from src.storage.repository_context import _utc_now, use_repository_clock
from tools.test import test_quality_postgres_claims
from tools.test.seed_queue_repository_test_context import _make_repo

repository = test_quality_postgres_claims.repository


@pytest.fixture
def queue(tmp_path):
    repo = _make_repo(tmp_path)
    repo.initialize()
    yield repo
    repo.engine.dispose()


def group(repo, key, *, done=0, pending=1, page=1, age=0, leased=False, failed=False):
    now = _utc_now()
    with repo.session_factory.begin() as session:
        session.add(
            Job(job_key=key, location_code=key, category="50025969", status="pending")
        )
        session.flush()
        session.execute(
            insert(Page),
            [
                {
                    "job_key": key,
                    "progress_key": f"{key}:{i}",
                    "sort_key": str(i),
                    "sort_order": i,
                    "st_param": "1",
                    "status": "exhausted"
                    if i < done
                    else "in_progress"
                    if leased
                    else "pending",
                    "next_page": page,
                    "last_success_page": page - 1 if page > 1 else None,
                    "leased_by": "other" if leased else None,
                    "lease_until": now + timedelta(hours=1) if leased else None,
                    "last_error": "temporary" if failed else None,
                    "retry_count": 3 if failed else 0,
                    "updated_at": now - timedelta(seconds=age),
                }
                for i in range(done + pending)
            ],
        )


def claim(repo):
    return repo.claim_seed_scan_page(
        "worker",
        parallel_sorts=True,
        breadth_first=True,
        failure_cooldown_threshold=3,
        failure_cooldown_seconds=3600,
    )


def test_started_group_finishes_before_new_shallow_groups(queue):
    group(queue, "bincheng", done=9, pending=3, page=40)
    group(queue, "yangxin", done=1, pending=11)
    group(queue, "new")
    for _ in range(3):
        task = claim(queue)
        assert task["job_key"] == "bincheng"
        queue.complete_seed_scan_page(
            progress_key=task["progress_key"],
            page=task["page"],
            item_count=0,
            has_next=False,
        )
    assert claim(queue)["job_key"] == "yangxin"


def test_wait_protection_advances_deep_work_despite_new_shallow_arrivals(queue):
    now = _utc_now()
    with use_repository_clock(lambda: now):
        group(queue, "old-deep", page=80, age=1900)
        for i in range(8):
            group(queue, f"fresh-{i}", done=11, pending=1)
        assert claim(queue)["job_key"] == "old-deep"


def test_normalizing_a_whole_window_does_not_lose_the_last_claim(queue):
    group(queue, "many", done=1, pending=130)
    with queue.session_factory.begin() as session:
        for row in session.scalars(select(Page).where(Page.status == "pending")):
            row.max_page = 1
            row.next_page = 2
        session.get(Page, "many:130").max_page = 3
    task = claim(queue)
    assert task is not None
    assert task["progress_key"] == "many:130"


def test_archived_and_foreign_jobs_never_receive_claims(queue):
    group(queue, "archived", done=11, age=7200)
    group(queue, "foreign", done=11, age=7200)
    group(queue, "owned")
    with queue.session_factory.begin() as session:
        session.get(Job, "archived").status = "archived"
        session.get(Job, "foreign").metadata_json = {
            "seed_scan_policy": "generic",
            "source_platform": "fixture",
        }
    assert claim(queue)["job_key"] == "owned"


def test_unstarted_old_work_is_not_starved_by_started_groups(queue):
    group(queue, "old-new", age=1900)
    group(queue, "almost-done", done=11)
    assert claim(queue)["job_key"] == "old-new"


def test_age_protection_keeps_oldest_first_not_smallest_remaining(queue):
    group(queue, "old-large", page=80, pending=12, age=7200)
    group(queue, "new-small", done=11, age=1900)
    assert claim(queue)["job_key"] == "old-large"


def test_closure_does_not_override_leases_or_failure_cooldown(queue):
    group(queue, "leased", done=11, page=40, age=1900, leased=True)
    group(queue, "cooling", done=11, page=40, age=1900, failed=True)
    group(queue, "available")
    assert claim(queue)["job_key"] == "available"
    with queue.session_factory() as session:
        assert (
            session.scalars(
                select(Page).where(Page.job_key == "cooling", Page.status == "pending")
            )
            .one()
            .retry_count
            == 3
        )


def test_one_slot_in_four_closes_a_region_not_just_one_category(queue):
    group(queue, "old", page=6, pending=5, age=7200)
    group(queue, "A:near-job", done=4, age=4000)
    group(queue, "A:other-job", done=2, age=4000)
    group(queue, "B:near", done=5, age=3600)
    with queue.session_factory.begin() as s:
        for key in ("A:near-job", "A:other-job"):
            s.get(Job, key).location_code = "A"
    for wanted in ("old", "old", "old", "B:near", "old"):
        task = claim(queue)
        assert task["job_key"] == wanted
        queue.complete_seed_scan_page(
            progress_key=task["progress_key"],
            page=task["page"],
            item_count=10,
            has_next=True,
        )


def test_region_slot_does_not_promote_failures_foreign_locked_or_blocked_siblings(
    queue,
):
    group(queue, "old", page=6, pending=5, age=7200)
    group(queue, "cooling", done=5, failed=True)
    group(queue, "leased", done=4, leased=True)
    group(queue, "foreign", done=5)
    group(queue, "blocked-sibling", done=3, pending=2)
    with queue.session_factory.begin() as s:
        s.get(Job, "foreign").metadata_json = {
            "seed_scan_policy": "generic",
            "source_platform": "fixture",
        }
        s.get(Page, "blocked-sibling:3").status = "blocked"
    for _ in range(4):
        task = claim(queue)
        assert task["job_key"] == "old"
        queue.complete_seed_scan_page(
            progress_key=task["progress_key"],
            page=task["page"],
            item_count=10,
            has_next=True,
        )


def test_region_slot_counts_other_sources_but_only_claims_owned_work(queue):
    group(queue, "old", pending=5, age=7200)
    group(queue, "A-local", done=4, age=5000)
    group(queue, "A-foreign", done=3)
    group(queue, "B-local", age=3600)
    group(queue, "B-foreign", done=4, pending=0)
    with queue.session_factory.begin() as s:
        for area in ("A", "B"):
            s.get(Job, area + "-local").location_code = area
            other = s.get(Job, area + "-foreign")
            other.location_code = area
            other.metadata_json = {
                "seed_scan_policy": "generic",
                "source_platform": "fixture",
            }
        s.get(Job, "B-foreign").status = "completed"
    for wanted in ("old", "old", "old", "B-local"):
        task = claim(queue)
        assert task["job_key"] == wanted
        queue.complete_seed_scan_page(
            progress_key=task["progress_key"],
            page=task["page"],
            item_count=10,
            has_next=True,
        )


def test_other_claim_modes_do_not_consume_region_slots(queue):
    for parallel, breadth, policy in (
        (False, True, None),
        (True, False, None),
        (True, True, GenericSeedScanPolicy()),
    ):
        assert (
            queue.claim_seed_scan_page(
                "worker", parallel_sorts=parallel, breadth_first=breadth, policy=policy
            )
            is None
        )
    group(queue, "old", page=6, pending=8, age=7200)
    group(queue, "near", done=2, age=3600)
    for wanted in ("old", "old", "old", "near") * 2:
        task = claim(queue)
        assert task["job_key"] == wanted
        queue.complete_seed_scan_page(
            progress_key=task["progress_key"],
            page=task["page"],
            item_count=10,
            has_next=True,
        )


def advance(queue, expected, *, has_next=True):
    task = claim(queue)
    assert task["job_key"] == expected
    queue.complete_seed_scan_page(
        progress_key=task["progress_key"],
        page=task["page"],
        item_count=10,
        has_next=has_next,
    )


def test_clean_tail_advances_when_every_last_single_is_retrying(queue):
    group(queue, "old", page=6, pending=16, age=7200)
    group(queue, "retry", done=11, failed=True)
    group(queue, "three", done=9, pending=3, page=8, age=4000)
    group(queue, "two", done=10, pending=2, page=8, age=3600)
    for wanted in ("two", "two", "three"):
        for _ in range(3):
            advance(queue, "old")
        advance(queue, wanted, has_next=False)
    with queue.session_factory() as session:
        assert session.get(Job, "two").status == "completed"
        assert session.get(Job, "three").status == "pending"
        assert session.get(Page, "retry:11").retry_count == 3


def test_clean_tail_requires_exhausted_history_and_no_problem_siblings(queue):
    group(queue, "old", pending=6, age=7200)
    group(queue, "new", pending=2)
    group(queue, "large", done=8, pending=4)
    group(queue, "error", done=10, pending=2)
    group(queue, "different-category", done=5, pending=1, failed=True)
    group(queue, "near", done=5, pending=1)
    with queue.session_factory.begin() as s:
        s.get(Page, "error:11").last_error = "retryable"
        s.get(Job, "different-category").location_code = "near"
    for _ in range(4):
        advance(queue, "old")


def test_region_slot_reaches_next_rank_after_full_leased_window(queue, monkeypatch):
    monkeypatch.setattr(seed_scan_candidates, "CANDIDATE_BATCH_SIZE", 2)
    group(queue, "old", pending=6, age=7200)
    group(queue, "leased", done=10, pending=2, leased=True)
    group(queue, "available", done=9, pending=3)
    for _ in range(3):
        advance(queue, "old")
    advance(queue, "available")


def test_region_priority_counts_across_categories_and_never_ends_deep_pages(queue):
    group(queue, "old", pending=6, age=7200)
    group(queue, "a", done=5, page=45, age=4000)
    group(queue, "b", done=5, page=38, age=3000)
    group(queue, "archived", pending=4)
    with queue.session_factory.begin() as s:
        for key in ("a", "b", "archived"):
            s.get(Job, key).location_code = "same-region"
        s.get(Job, "archived").status = "archived"
    for _ in range(3):
        advance(queue, "old")
    advance(queue, "a")
    with queue.session_factory() as s:
        assert s.get(Page, "a:5").next_page == 46
        assert s.get(Page, "a:5").status == "pending"
        assert s.get(Job, "a").status == "pending"


@pytest.mark.integration
def test_postgres_fourth_claim_finishes_region_only_after_last_page(repository):
    group(repository, "older", pending=5, age=7200)
    group(repository, "last", done=2, age=3600)
    for wanted in ("older", "older", "older", "last"):
        task = claim(repository)
        assert task["job_key"] == wanted
        with repository.session_factory() as s:
            assert s.get(Page, "last:2").status != "exhausted"
        repository.complete_seed_scan_page(
            progress_key=task["progress_key"],
            page=task["page"],
            item_count=2,
            has_next=wanted != "last",
        )
    with repository.session_factory() as s:
        assert set(s.scalars(select(Page.status).where(Page.job_key == "last"))) == {
            "exhausted"
        }
        assert set(s.scalars(select(Page.status).where(Page.job_key == "older"))) == {
            "pending"
        }
