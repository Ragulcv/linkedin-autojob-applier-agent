from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from agents.models import JobListing


class JobStore:
    def __init__(self, db_path: str | Path = "db/jobs.db"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def _init_db(self) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_key TEXT PRIMARY KEY,
                    job_id TEXT,
                    canonical_url TEXT,
                    title TEXT,
                    company TEXT,
                    location TEXT,
                    status TEXT,
                    first_seen_at TEXT,
                    updated_at TEXT,
                    description TEXT,
                    company_url TEXT,
                    match_score INTEGER,
                    notes TEXT
                )
                """
            )

    @staticmethod
    def _job_key(job_id: str, canonical_url: str) -> str:
        return job_id or canonical_url

    def has_applied(self, job_id: str, canonical_url: str) -> bool:
        job_key = self._job_key(job_id, canonical_url)
        if not job_key:
            return False
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM jobs WHERE job_key = ? AND status = 'applied'",
                (job_key,),
            ).fetchone()
        return row is not None

    def save_job(
        self,
        job: JobListing,
        status: str,
        match_score: int = 0,
        notes: dict[str, object] | None = None,
    ) -> None:
        job_key = self._job_key(job.job_id, job.url)
        if not job_key:
            raise ValueError("Job must have at least a job_id or canonical URL.")
        now = datetime.utcnow().isoformat()
        notes_json = json.dumps(notes or {}, ensure_ascii=False)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO jobs (
                    job_key, job_id, canonical_url, title, company, location, status,
                    first_seen_at, updated_at, description, company_url, match_score, notes
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_key) DO UPDATE SET
                    job_id = excluded.job_id,
                    canonical_url = excluded.canonical_url,
                    title = excluded.title,
                    company = excluded.company,
                    location = excluded.location,
                    status = excluded.status,
                    updated_at = excluded.updated_at,
                    description = excluded.description,
                    company_url = excluded.company_url,
                    match_score = excluded.match_score,
                    notes = excluded.notes
                """,
                (
                    job_key,
                    job.job_id,
                    job.url,
                    job.title,
                    job.company,
                    job.location,
                    status,
                    now,
                    now,
                    job.description,
                    job.company_url,
                    match_score,
                    notes_json,
                ),
            )

    def get_stats(self) -> dict[str, int]:
        with self._connect() as connection:
            applied = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'applied'"
            ).fetchone()[0]
            manual_review = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'manual_review'"
            ).fetchone()[0]
            failed = connection.execute(
                "SELECT COUNT(*) FROM jobs WHERE status = 'failed'"
            ).fetchone()[0]
        return {
            "applied": int(applied),
            "manual_review": int(manual_review),
            "failed": int(failed),
        }
