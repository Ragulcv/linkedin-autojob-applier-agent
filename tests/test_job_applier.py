from __future__ import annotations

from agents.job_applier import FieldAnswerResolver
from config import ProfileSettings


def build_profile() -> ProfileSettings:
    return ProfileSettings(
        phone="555-123-4567",
        email="bot@example.com",
        years_experience="3",
        city="New York",
        linkedin_url="https://www.linkedin.com/in/test/",
        website_url="https://example.com",
        salary_expectation="120000",
        needs_visa_sponsorship=False,
        willing_to_relocate=True,
        authorized_to_work_in_us=True,
    )


def test_field_answer_resolver_maps_common_text_fields():
    resolver = FieldAnswerResolver(build_profile())

    assert resolver.text_answer("Phone number") == "555-123-4567"
    assert resolver.text_answer("LinkedIn profile") == "https://www.linkedin.com/in/test/"
    assert resolver.text_answer("Years of experience") == "3"


def test_field_answer_resolver_maps_boolean_questions():
    resolver = FieldAnswerResolver(build_profile())

    assert resolver.boolean_answer("Will you require visa sponsorship?") is False
    assert resolver.boolean_answer("Are you authorized to work in the US?") is True
    assert resolver.boolean_answer("Are you willing to relocate?") is True


def test_field_answer_resolver_selects_numeric_options():
    resolver = FieldAnswerResolver(build_profile())

    assert resolver.select_option("Years of experience", ["0-1", "2-4", "5+"]) == "2-4"
    assert resolver.radio_option("Will you require visa sponsorship?", ["Yes", "No"]) == "No"
