from __future__ import annotations

from agents.models import JobListing
from db.store import JobStore


def test_store_tracks_applied_jobs(tmp_path):
    store = JobStore(tmp_path / "jobs.db")
    job = JobListing(
        job_id="12345",
        title="Software Engineer",
        company="Example Corp",
        location="Remote",
        url="https://www.linkedin.com/jobs/view/12345/",
        is_easy_apply=True,
    )

    store.save_job(job, status="applied", match_score=75, notes={"reason": "Strong fit"})

    assert store.has_applied("12345", job.url) is True
    stats = store.get_stats()
    assert stats["applied"] == 1
    assert stats["manual_review"] == 0
