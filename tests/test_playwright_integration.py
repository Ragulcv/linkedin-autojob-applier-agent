from __future__ import annotations

import os
from pathlib import Path

import pytest

from agents.job_applier import JobApplier
from agents.job_searcher import JobSearcher
from agents.models import JobListing
from browser.session import LinkedInBrowser
from config import ApplySettings, BrowserSettings, JobPreferences, ProfileSettings
from db.store import JobStore


FIXTURES = Path(__file__).parent / "fixtures"


class StubDecisionMaker:
    def __init__(self):
        self.preferences = JobPreferences()

    async def answer_application_question(self, question, job, profile, max_chars=180):
        return "I am a strong fit for this role."


@pytest.mark.skipif(
    os.getenv("RUN_PLAYWRIGHT_TESTS") != "1",
    reason="Set RUN_PLAYWRIGHT_TESTS=1 to run browser integration tests.",
)
async def test_job_detail_and_apply_flow(tmp_path):
    browser = LinkedInBrowser(
        BrowserSettings(
            headed=False,
            cookies_path=tmp_path / "cookies.json",
            artifacts_dir=tmp_path / "artifacts",
        )
    )
    await browser.start()
    try:
        searcher = JobSearcher(browser)
        detail_job = JobListing(
            job_id="fixture-detail",
            title="Fixture Job",
            company="Example Corp",
            location="Remote",
            url=(FIXTURES / "job_detail.html").resolve().as_uri(),
            is_easy_apply=True,
        )
        detailed = await searcher.get_job_details(detail_job)
        assert "Build backend services in Python" in detailed.description

        store = JobStore(tmp_path / "jobs.db")
        profile = ProfileSettings(
            phone="555-123-4567",
            email="bot@example.com",
            years_experience="3",
        )
        applier = JobApplier(
            browser,
            store,
            profile,
            StubDecisionMaker(),
            ApplySettings(max_apply_steps=3),
        )
        apply_job = JobListing(
            job_id="fixture-apply",
            title="Fixture Apply",
            company="Example Corp",
            location="Remote",
            url=(FIXTURES / "easy_apply_success.html").resolve().as_uri(),
            is_easy_apply=True,
        )
        status = await applier.apply_to_job(apply_job, match_score=85)
        assert status == "applied"
        assert store.has_applied(apply_job.job_id, apply_job.url) is True
    finally:
        await browser.close()
