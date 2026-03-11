from __future__ import annotations

from pathlib import Path

from agents.job_searcher import build_search_url, parse_job_details, parse_search_results
from agents.models import JobListing


FIXTURES = Path(__file__).parent / "fixtures"


def test_build_search_url_is_deterministic():
    url = build_search_url(
        keywords="Software Engineer",
        location="Remote",
        remote=True,
        easy_apply_only=True,
        posted_within="week",
        experience_level=["entry", "mid-senior"],
    )

    assert "keywords=Software+Engineer" in url
    assert "location=Remote" in url
    assert "f_WT=2" in url
    assert "f_AL=true" in url
    assert "f_TPR=r604800" in url
    assert "f_E=2%2C4" in url


def test_parse_search_results_dedupes_cards():
    html = (FIXTURES / "job_search_results.html").read_text(encoding="utf-8")
    jobs = parse_search_results(html)

    assert len(jobs) == 2
    assert jobs[0].job_id == "12345"
    assert jobs[0].is_easy_apply is True
    assert jobs[1].company == "Remote Labs"


def test_parse_job_details_populates_description_and_company_url():
    html = (FIXTURES / "job_detail.html").read_text(encoding="utf-8")
    job = JobListing(
        job_id="12345",
        title="Software Engineer",
        company="Example Corp",
        location="New York, NY",
        url="https://www.linkedin.com/jobs/view/12345/",
        is_easy_apply=True,
    )

    detailed = parse_job_details(html, job)

    assert "Build backend services in Python" in detailed.description
    assert detailed.company_url == "https://www.linkedin.com/company/example-corp/"
