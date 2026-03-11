from __future__ import annotations

import pytest

from config import ConfigError, load_config


def set_required_env(monkeypatch):
    monkeypatch.setenv("LINKEDIN_EMAIL", "bot@example.com")
    monkeypatch.setenv("LINKEDIN_PASSWORD", "password-123")
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")


def test_load_config_from_env(monkeypatch):
    set_required_env(monkeypatch)
    monkeypatch.setenv("SEARCH_QUERIES_JSON", '[{"keywords":"Software Engineer","location":"Remote"}]')
    monkeypatch.setenv("SKILLS_JSON", '["Python","Playwright"]')
    config = load_config()

    assert config.linkedin_email == "bot@example.com"
    assert config.search_queries[0].keywords == "Software Engineer"
    assert config.skills == ("Python", "Playwright")
    assert config.browser.headed is True


def test_load_config_requires_required_env(monkeypatch):
    monkeypatch.delenv("LINKEDIN_EMAIL", raising=False)
    monkeypatch.delenv("LINKEDIN_PASSWORD", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    with pytest.raises(ConfigError):
        load_config()
