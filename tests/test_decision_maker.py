from __future__ import annotations

from llm.decision_maker import parse_decision_response


def test_parse_decision_response_accepts_json_code_fence():
    decision = parse_decision_response(
        """```json
        {"should_apply": true, "match_score": 82, "reason": "Strong fit", "red_flags": []}
        ```"""
    )

    assert decision.should_apply is True
    assert decision.match_score == 82
    assert decision.reason == "Strong fit"


def test_parse_decision_response_falls_back_on_invalid_json():
    decision = parse_decision_response("not-json")

    assert decision.should_apply is False
    assert decision.match_score == 0
    assert "invalid_llm_response" in decision.red_flags
