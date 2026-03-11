# LinkedIn Playwright Agent

This repo now contains a local-only LinkedIn search/apply agent built around Playwright, OpenAI, and SQLite.

## Warning

LinkedIn actively detects automation and can restrict or ban accounts that use it. Use a secondary account, keep run caps low, and test slowly.

## Architecture

- `main.py`: async orchestrator
- `config.py`: typed settings layer loaded from `.env`
- `browser/session.py`: Playwright session, cookies, stealth, humanized actions, artifacts
- `agents/job_searcher.py`: LinkedIn job search URL builder, HTML parsing, detail loading
- `agents/job_applier.py`: Easy Apply automation with manual-review fallback
- `llm/decision_maker.py`: OpenAI job-fit scoring and freeform answer generation
- `db/store.py`: SQLite tracking for job statuses

The legacy Selenium base is preserved on branch `codex/legacy-selenium-base`.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

## Configure

Copy `.env.example` to `.env` and fill in at least:

- `LINKEDIN_EMAIL`
- `LINKEDIN_PASSWORD`
- `OPENAI_API_KEY`

The typed config surface is defined in [config.py](/Users/ragul/Applications/codex projects/Linkedin automater/config.py). Most runtime values can be overridden from `.env`.

## Run

```bash
python main.py
```

Runtime state is stored in:

- `cookies/linkedin_session.json`
- `db/jobs.db`
- `artifacts/`

## Test

```bash
pytest
```

Browser-backed integration tests are skipped by default. Run them with:

```bash
RUN_PLAYWRIGHT_TESTS=1 pytest tests/test_playwright_integration.py
```
