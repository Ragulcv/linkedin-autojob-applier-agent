from __future__ import annotations

import logging
import re
from typing import Iterable
from urllib.parse import urlencode

from bs4 import BeautifulSoup

from agents.models import JobListing
from browser.session import LinkedInBrowser

logger = logging.getLogger(__name__)

EXPERIENCE_LEVEL_CODES = {
    "internship": "1",
    "entry": "2",
    "associate": "3",
    "mid-senior": "4",
    "mid-senior level": "4",
    "director": "5",
    "executive": "6",
}
TIME_FILTERS = {
    "day": "r86400",
    "week": "r604800",
    "month": "r2592000",
}
JOB_CARD_SELECTOR = "li.jobs-search-results__list-item, div.job-card-container, li[data-occludable-job-id]"
DETAIL_DESCRIPTION_SELECTOR = ".jobs-description__content, .jobs-box__html-content, .jobs-description-content__text, [class*='description']"
DETAIL_COMPANY_SELECTOR = ".jobs-unified-top-card__company-name a, a[class*='company-name']"


def clean_text(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\s+", " ", value).strip()


def extract_job_id(url: str) -> str:
    match = re.search(r"/jobs/view/(\d+)", url)
    return match.group(1) if match else ""


def canonicalize_job_url(href: str | None) -> str:
    if not href:
        return ""
    href = href.strip()
    if href.startswith("/"):
        href = f"https://www.linkedin.com{href}"
    job_id = extract_job_id(href)
    if job_id:
        return f"https://www.linkedin.com/jobs/view/{job_id}/"
    return href


def build_search_url(
    keywords: str,
    location: str = "",
    remote: bool = False,
    easy_apply_only: bool = True,
    posted_within: str = "week",
    experience_level: Iterable[str] | None = None,
) -> str:
    params: list[tuple[str, str]] = [("keywords", keywords)]
    if location:
        params.append(("location", location))
    if remote:
        params.append(("f_WT", "2"))
    if easy_apply_only:
        params.append(("f_AL", "true"))
    if posted_within in TIME_FILTERS:
        params.append(("f_TPR", TIME_FILTERS[posted_within]))
    if experience_level:
        levels = ",".join(
            EXPERIENCE_LEVEL_CODES[level]
            for level in experience_level
            if level in EXPERIENCE_LEVEL_CODES
        )
        if levels:
            params.append(("f_E", levels))
    return f"https://www.linkedin.com/jobs/search/?{urlencode(params)}"


def parse_search_results(html: str) -> list[JobListing]:
    soup = BeautifulSoup(html, "html.parser")
    cards = soup.select(JOB_CARD_SELECTOR)
    jobs: list[JobListing] = []
    seen: set[str] = set()

    for card in cards:
        link = card.select_one("a[href*='/jobs/view/']")
        if link is None:
            continue
        url = canonicalize_job_url(link.get("href"))
        job_id = extract_job_id(url)
        unique_key = job_id or url
        if not unique_key or unique_key in seen:
            continue
        seen.add(unique_key)

        title = clean_text(
            (card.select_one(".job-card-list__title") or link).get_text(" ", strip=True)
        )
        company = clean_text(
            (card.select_one(".job-card-container__primary-description")
             or card.select_one(".artdeco-entity-lockup__subtitle")
             or card.select_one("[class*='company-name']"))
            .get_text(" ", strip=True)
            if (
                card.select_one(".job-card-container__primary-description")
                or card.select_one(".artdeco-entity-lockup__subtitle")
                or card.select_one("[class*='company-name']")
            )
            else ""
        )
        location = clean_text(
            (card.select_one(".job-card-container__metadata-item")
             or card.select_one(".artdeco-entity-lockup__caption")
             or card.select_one("[class*='location']"))
            .get_text(" ", strip=True)
            if (
                card.select_one(".job-card-container__metadata-item")
                or card.select_one(".artdeco-entity-lockup__caption")
                or card.select_one("[class*='location']")
            )
            else ""
        )
        posted_time = clean_text(
            (card.select_one("time") or card.select_one(".job-card-list__footer-wrapper li"))
            .get_text(" ", strip=True)
            if (card.select_one("time") or card.select_one(".job-card-list__footer-wrapper li"))
            else ""
        )
        is_easy_apply = "easy apply" in card.get_text(" ", strip=True).lower()
        jobs.append(
            JobListing(
                job_id=job_id,
                title=title,
                company=company,
                location=location,
                url=url,
                is_easy_apply=is_easy_apply,
                posted_time=posted_time,
            )
        )
    return jobs


def parse_job_details(html: str, job: JobListing) -> JobListing:
    soup = BeautifulSoup(html, "html.parser")
    descriptions = [
        clean_text(element.get_text("\n", strip=True))
        for element in soup.select(DETAIL_DESCRIPTION_SELECTOR)
    ]
    job.description = max(descriptions, key=len, default="")
    company_link = soup.select_one(DETAIL_COMPANY_SELECTOR)
    job.company_url = company_link.get("href", "") if company_link else ""
    return job


class JobSearcher:
    def __init__(self, browser: LinkedInBrowser):
        self.browser = browser
        self.page = browser.page

    async def search_jobs(
        self,
        keywords: str,
        location: str = "",
        remote: bool = False,
        easy_apply_only: bool = True,
        posted_within: str = "week",
        experience_level: list[str] | None = None,
        limit: int = 25,
    ) -> list[JobListing]:
        if self.page is None:
            raise RuntimeError("Browser page is not initialized.")

        search_url = build_search_url(
            keywords=keywords,
            location=location,
            remote=remote,
            easy_apply_only=easy_apply_only,
            posted_within=posted_within,
            experience_level=experience_level,
        )
        logger.info("Searching LinkedIn jobs at %s", search_url)
        await self.page.goto(search_url, wait_until="domcontentloaded")
        await self.browser.human_delay(2.0, 4.0)

        jobs_by_key: dict[str, JobListing] = {}

        while len(jobs_by_key) < limit:
            await self._scroll_job_list()
            html = await self.page.content()
            for job in parse_search_results(html):
                job_key = job.job_id or job.url
                jobs_by_key.setdefault(job_key, job)
                if len(jobs_by_key) >= limit:
                    break

            next_button = self.page.locator('button[aria-label="Next"]').first
            if await next_button.count() == 0 or not await next_button.is_enabled():
                break
            await next_button.click()
            await self.browser.human_delay(2.0, 4.0)

        return list(jobs_by_key.values())[:limit]

    async def get_job_details(self, job: JobListing) -> JobListing:
        if self.page is None:
            raise RuntimeError("Browser page is not initialized.")
        await self.page.goto(job.url, wait_until="domcontentloaded")
        await self.browser.human_delay(2.0, 3.0)

        see_more = self.page.locator(
            'button[aria-label*="See more"], button[aria-label*="see more"], button:has-text("See more")'
        ).first
        if await see_more.count() > 0:
            try:
                await see_more.click()
                await self.browser.human_delay(0.5, 1.0)
            except Exception:
                logger.debug("Unable to expand job description for %s", job.url)

        return parse_job_details(await self.page.content(), job)

    async def _scroll_job_list(self) -> None:
        if self.page is None:
            return
        job_list = self.page.locator(
            ".jobs-search-results-list, .jobs-search-results__list, .scaffold-layout__list"
        ).first
        if await job_list.count() > 0:
            for _ in range(3):
                await job_list.evaluate("(element) => { element.scrollTop += 500; }")
                await self.browser.human_delay(0.4, 1.0)
        else:
            await self.browser.human_scroll("down", 500)
