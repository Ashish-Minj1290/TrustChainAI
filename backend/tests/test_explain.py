import httpx
import pytest

from app import engine, explain, risk_model


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUSTCHAIN_DB", str(tmp_path / "t.db"))
    risk_model.reset()
    for var in ("LLM_PROVIDERS", "GEMINI_API_KEY", "GEMINI_MODEL", "OPENROUTER_API_KEY", "OPENROUTER_MODEL",
                "XAI_API_KEY", "XAI_MODEL"):
        monkeypatch.delenv(var, raising=False)


def test_configured_needs_key_and_model_and_keeps_order(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDERS", "grok, openrouter, gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "g"); monkeypatch.setenv("GEMINI_MODEL", "gm")
    monkeypatch.setenv("OPENROUTER_API_KEY", "o")  # no model -> skipped
    monkeypatch.setenv("XAI_API_KEY", "x"); monkeypatch.setenv("XAI_MODEL", "xm")
    assert [c[0] for c in explain.configured()] == ["grok", "gemini"]


def _failing():
    raise RuntimeError("HTTP 429: rate limited")
    yield  # makes this a generator, like a real provider stream


def test_falls_through_failing_and_empty_providers():
    streams = {"broken": _failing, "empty": lambda: iter([]), "ok": lambda: iter(["Hello", " world"])}
    chain = [("gemini", "u", "k", "broken"), ("openrouter", "u", "k", "empty"), ("grok", "u", "k", "ok")]
    name, model, first, rest = explain.first_working(chain, lambda url, key, model: streams[model]())
    assert (name, model, first, list(rest)) == ("grok", "ok", "Hello", [" world"])


def test_all_fail_lists_every_error():
    streams = {"empty": lambda: iter([]), "broken": _failing}
    chain = [("gemini", "u", "k", "empty"), ("openrouter", "u", "k", "broken")]
    with pytest.raises(RuntimeError, match="gemini: empty response; openrouter: HTTP 429"):
        explain.first_working(chain, lambda url, key, model: streams[model]())


def test_stream_parses_sse_and_reports_http_errors():
    sse = ('data: {"choices":[{"delta":{"content":"Rej"}}]}\n\n'
           ': keep-alive\n\n'
           'data: {"choices":[{"delta":{"content":"ected"}}]}\n\n'
           'data: [DONE]\n\n')
    ok = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=sse)))
    assert "".join(explain._stream(ok, "https://x/v1", "k", "m", [])) == "Rejected"
    bad = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(401, text="bad key")))
    with pytest.raises(RuntimeError, match="HTTP 401"):
        next(explain._stream(bad, "https://x/v1", "k", "m", []))


def test_facts_come_from_a_real_trace_and_no_provider_is_a_clear_error():
    trace = engine.decide({
        "application_form": {"income": 9000, "debt": 1200, "employment_years": 6.0, "age": 35, "loan_amount": 60000},
        "credit_bureau": {"credit_score": 720, "debt": 1200},
        "bank_statements": {"income": 6000, "debt": 1200},
        "employer_verification": {"income": 6000, "employment_years": 6.0},
        "kyc_registry": {"age": 35, "identity_verified": True},
    })
    trace["outcome"] = {"actual_default": True, "correct": False}
    f = explain.facts(trace)
    assert f["decision"] == trace["decision"]["outcome"]
    assert 6000 <= f["resolved_features"]["income"] <= 9000 and "actual_outcome" not in str(f)  # no hindsight
    assert any(c["field"] == "income" for c in f["conflicts"])  # 9000 vs 6000 is a conflict
    with pytest.raises(LookupError, match="No AI provider configured"):
        explain.review(trace)


SOURCES = {
    "application_form": {"income": 6000, "debt": 1200, "employment_years": 6.0, "age": 35, "loan_amount": 60000},
    "credit_bureau": {"credit_score": 720, "debt": 1200},
    "bank_statements": {"income": 6000, "debt": 1200},
    "employer_verification": {"income": 6000, "employment_years": 6.0},
    "kyc_registry": {"age": 35, "identity_verified": True},
}


def test_ai_mode_records_who_decided_and_hides_the_model_score():
    seen = {}
    def fake_ai(facts):
        seen.update(facts)
        return {"provider": "gemini", "model": "m", "decision": "REFER", "reason": "Wants a human look.", "raw": "{}"}
    t = engine.decide(SOURCES, mode="ai", ai_decider=fake_ai)
    assert t["decision"] == {"outcome": "REFER", "reason": "AI decision: Wants a human look.", "mode": "ai", "decided_by": "ai"}
    assert t["reasoning"]["ai"]["provider"] == "gemini" and "p_default" not in str(seen)
    assert engine.decide(SOURCES)["decision"]["decided_by"] == "model"


def test_guardrails_win_before_the_ai_is_asked():
    underage = {**SOURCES, "application_form": {**SOURCES["application_form"], "age": 16},
                "kyc_registry": {"age": 16, "identity_verified": True}}
    def never(facts):
        raise AssertionError("AI must not be asked when a guardrail decides")
    t = engine.decide(underage, mode="ai", ai_decider=never)
    assert t["decision"]["decided_by"] == "guardrail" and t["decision"]["mode"] == "ai"


def test_parse_decision_tolerates_fences_and_rejects_garbage():
    assert explain.parse_decision('```json\n{"decision": "approve", "reason": "ok"}\n```') == ("APPROVE", "ok")
    with pytest.raises(RuntimeError, match="no valid decision"):
        explain.parse_decision("I think you should approve.")


def test_ai_vs_model_grades_both_calls_on_the_same_applicants():
    from app import main
    decisions = [
        {"id": "a", "decision": {"outcome": "REJECT", "decided_by": "ai"}, "reasoning": {"model_says": "APPROVE"}},
        {"id": "b", "decision": {"outcome": "REFER", "decided_by": "ai"}, "reasoning": {"model_says": "REJECT"}},
        {"id": "c", "decision": {"outcome": "APPROVE", "reason": "Model recommendation with 90% confidence"},
         "reasoning": {"model_says": "APPROVE"}},  # pre-modes record
        {"id": "d", "decision": {"outcome": "REFER", "reason": "Policy P3 requires human review"},
         "reasoning": {"model_says": "APPROVE"}},  # pre-modes guardrail
    ]
    outcomes = [{"decision_id": "a", "actual_default": True}, {"decision_id": "b", "actual_default": True},
                {"decision_id": "c", "actual_default": False}, {"decision_id": "d", "actual_default": False}]
    r = main.ai_vs_model(decisions, outcomes)
    h = r["head_to_head"]
    assert (h["ai"]["accuracy"], h["ai"]["referred"], h["model"]["accuracy"]) == (1.0, 1, 0.5)
    assert (h["disagreed"], h["ai_right_when_disagreed"], h["model_right_when_disagreed"],
            h["ai_referred_when_disagreed"]) == (2, 1, 1, 1)
    assert r["by_decider"]["model"]["correct"] == 1 and r["by_decider"]["guardrail"]["referred"] == 1
