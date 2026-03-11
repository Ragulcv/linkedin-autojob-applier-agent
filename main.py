from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path

from agents.job_applier import JobApplier
from agents.job_searcher import JobSearcher
from browser.session import LinkedInBrowser
from config import ConfigError, load_config
from db.store import JobStore
from llm.decision_maker import DecisionMaker


def configure_logging(log_level: str, log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
    )


async def run() -> None:
    config = load_config()
    configure_logging(config.log_level, config.browser.logs_dir / "agent.log")
    logger = logging.getLogger(__name__)

    logger.info("Starting LinkedIn Playwright agent.")
    browser = LinkedInBrowser(config.browser)
    store = JobStore(config.database_path)
    decision_maker = DecisionMaker(config.openai_api_key, config.skills, config.preferences)

    total_applied = 0
    total_evaluated = 0

    try:
        await browser.start()

        if not await browser.is_logged_in():
            logger.info("No active LinkedIn session detected. Logging in.")
            await browser.login(config.linkedin_email, config.linkedin_password)
        else:
            logger.info("Reusing existing LinkedIn session from cookies.")

        await browser.ensure_english_ui()

        searcher = JobSearcher(browser)
        applier = JobApplier(browser, store, config.profile, decision_maker, config.apply)

        for query in config.search_queries:
            if total_applied >= config.apply.max_applications_per_run:
                break

            jobs = await searcher.search_jobs(
                keywords=query.keywords,
                location=query.location,
                remote=config.filters.remote,
                easy_apply_only=config.filters.easy_apply_only,
                posted_within=config.filters.posted_within,
                experience_level=list(config.filters.experience_level),
                limit=config.apply.jobs_per_query,
            )

            logger.info("Query '%s' returned %s candidate jobs.", query.keywords, len(jobs))

            for job in jobs:
                if total_applied >= config.apply.max_applications_per_run:
                    break

                if store.has_applied(job.job_id, job.url):
                    logger.info("Skipping already applied job %s @ %s.", job.title, job.company)
                    continue

                detailed_job = await searcher.get_job_details(job)
                decision = await decision_maker.evaluate_job(detailed_job)
                total_evaluated += 1

                logger.info(
                    "Decision for %s @ %s: score=%s should_apply=%s reason=%s",
                    detailed_job.title,
                    detailed_job.company,
                    decision.match_score,
                    decision.should_apply,
                    decision.reason,
                )

                if not decision.should_apply or decision.match_score < config.apply.min_match_score:
                    store.save_job(
                        detailed_job,
                        status="skipped_low_match",
                        match_score=decision.match_score,
                        notes={
                            "reason": decision.reason,
                            "red_flags": decision.red_flags,
                        },
                    )
                    continue

                status = await applier.apply_to_job(
                    detailed_job,
                    match_score=decision.match_score,
                    decision_reason=decision.reason,
                    red_flags=decision.red_flags,
                )
                if status == "applied":
                    total_applied += 1
                    await browser.human_delay(
                        config.apply.pause_after_apply_min_seconds,
                        config.apply.pause_after_apply_max_seconds,
                    )

        stats = store.get_stats()
        summary = {
            "evaluated_this_run": total_evaluated,
            "applied_this_run": total_applied,
            "total_applied": stats["applied"],
            "total_manual_review": stats["manual_review"],
            "total_failed": stats["failed"],
        }
        logger.info("Run summary: %s", json.dumps(summary))
        print(json.dumps(summary, indent=2))
    finally:
        await browser.close()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except ConfigError as exc:
        raise SystemExit(f"Configuration error: {exc}") from exc
