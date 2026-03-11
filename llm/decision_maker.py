from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict, dataclass

from openai import OpenAI

from agents.models import JobListing
from config import JobPreferences, ProfileSettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DecisionResult:
    should_apply: bool
    match_score: int
    reason: str
    red_flags: list[str]


def parse_decision_response(content: str) -> DecisionResult:
    payload = content.strip().strip("`")
    if payload.lower().startswith("json"):
        payload = payload[4:].strip()
    try:
        parsed = json.loads(payload)
    except json.JSONDecodeError:
        logger.warning("Unable to parse LLM decision payload: %s", content)
        return DecisionResult(
            should_apply=False,
            match_score=0,
            reason="LLM response could not be parsed.",
            red_flags=["invalid_llm_response"],
        )

    return DecisionResult(
        should_apply=bool(parsed.get("should_apply", False)),
        match_score=int(parsed.get("match_score", 0)),
        reason=str(parsed.get("reason", "No reason provided.")),
        red_flags=[str(item) for item in parsed.get("red_flags", [])],
    )


class DecisionMaker:
    def __init__(self, api_key: str, skills: tuple[str, ...], preferences: JobPreferences):
        self.client = OpenAI(api_key=api_key)
        self.skills = skills
        self.preferences = preferences

    async def evaluate_job(self, job: JobListing) -> DecisionResult:
        prompt = f"""Analyze this LinkedIn job and decide if it is worth applying to.

Job title: {job.title}
Company: {job.company}
Location: {job.location}
Job URL: {job.url}
Job description:
{job.description[:4000]}

Candidate skills: {", ".join(self.skills)}
Candidate preferences: {json.dumps(asdict(self.preferences))}

Respond as JSON with this exact shape:
{{
  "should_apply": true,
  "match_score": 0,
  "reason": "short explanation",
  "red_flags": ["list of concerns"]
}}
"""
        response = await asyncio.to_thread(
            self.client.chat.completions.create,
            model="gpt-4o-mini",
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
            max_tokens=250,
        )
        content = response.choices[0].message.content or ""
        return parse_decision_response(content)

    async def answer_application_question(
        self,
        question: str,
        job: JobListing,
        profile: ProfileSettings,
        max_chars: int = 180,
    ) -> str:
        prompt = f"""Answer this job application question concisely and professionally.

Question: {question}
Job title: {job.title}
Company: {job.company}
Job description:
{job.description[:2500]}

Candidate profile:
{json.dumps(asdict(profile), default=str)}

Rules:
- Answer directly.
- Stay under {max_chars} characters.
- Do not include bullet points.
- Do not invent certifications or authorizations that are not in the profile.

Return only the answer text."""
        try:
            response = await asyncio.to_thread(
                self.client.chat.completions.create,
                model="gpt-4o-mini",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4,
                max_tokens=150,
            )
        except Exception:
            logger.exception("Failed to generate an answer for application question '%s'.", question)
            return ""
        return (response.choices[0].message.content or "").strip()[:max_chars]
