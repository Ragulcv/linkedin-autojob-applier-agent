from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class JobListing:
    job_id: str
    title: str
    company: str
    location: str
    url: str
    is_easy_apply: bool
    posted_time: str = ""
    description: str = ""
    company_url: str = ""
    notes: dict[str, object] = field(default_factory=dict)
