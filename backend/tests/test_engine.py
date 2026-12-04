import pytest

from app import engine, feedback, ledger, risk_model

TRUTH = {"income": 6000, "debt": 1200, "credit_score": 720, "employment_years": 6.0, "age": 35,
         "loan_amount": 60000, "identity_verified": True}


def sources(**overrides):
    s = {
        "application_form": {"income": 6000, "debt": 1200, "employment_years": 6.0, "age": 35, "loan_amount": 60000},
        "credit_bureau": {"credit_score": 720, "debt": 1200},
        "bank_statements": {"income": 6000, "debt": 1200},
        "employer_verification": {"income": 6000, "employment_years": 6.0},
        "kyc_registry": {"age": 35, "identity_verified": True},
    }
    for path, v in overrides.items():
        src, field = path.split("__")
        if v is None:
            s[src].pop(field) if field != "ALL" else s.pop(src)
        else:
            s[src][field] = v
    return s


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUSTCHAIN_DB", str(tmp_path / "t.db"))
    risk_model.reset()
    yield
    risk_model.reset()


def test_clean_applicant_is_approved_with_full_trace():
    t = engine.decide(sources())
    assert t["decision"]["outcome"] == "APPROVE"
    for stage in ["evidence", "reasoning", "uncertainty", "conflicts", "policy", "decision"]:
        assert stage in t
    assert t["conflicts"] == [] and t["uncertainty"]["missing_info"]["completeness"] == 1.0


def test_inflated_income_is_a_conflict():
    t = engine.decide(sources(application_form__income=9500))
    c = [c for c in t["conflicts"] if c["field"] == "income"]
    assert c and c[0]["severity"] in ("high", "critical")
    assert any(e["type"] == "conflicts" for e in t["graph"]["edges"])


def test_missing_source_lowers_confidence():
    full = engine.decide(sources())
    partial = engine.decide(sources(employer_verification__ALL=None))
    assert "employer_verification" in partial["uncertainty"]["missing_info"]["missing_sources"]
    assert partial["uncertainty"]["raw_confidence"] < full["uncertainty"]["raw_confidence"]


def test_policy_overrides_model():
    t = engine.decide(sources(application_form__age=16, kyc_registry__age=16))
    assert t["reasoning"]["model_says"] == "APPROVE"
    assert t["decision"]["outcome"] == "REJECT" and "P1" in t["policy"]["fired"]


def test_missing_model_input_refers():
    t = engine.decide(sources(credit_bureau__credit_score=None))
    assert t["decision"]["outcome"] == "REFER" and t["reasoning"]["p_default"] is None


def test_invalid_input_rejected():
    with pytest.raises(ValueError):
        engine.decide({"made_up_source": {"income": 1}})
    with pytest.raises(ValueError):
        engine.decide(sources(bank_statements__income=-5))


def test_ledger_detects_tampering():
    engine.decide(sources())
    engine.decide(sources())
    assert ledger.verify()["valid"]
    ledger.tamper_one()
    v = ledger.verify()
    assert not v["valid"] and v["broken_at_seq"] == 1


def test_outcome_updates_source_trust_and_attributes_error():
    # application form lies about income and debt: the model sees a safer applicant than reality
    risky_truth = {**TRUTH, "income": 2500, "debt": 1500}
    lying = sources(application_form__income=9000, application_form__debt=300,
                    bank_statements__ALL=None, employer_verification__ALL=None)
    t = engine.decide(lying)
    assert t["reasoning"]["p_default"] < 0.35  # fooled
    before = ledger.trust_value(ledger.get_trust(), "application_form.income")
    o = feedback.record_outcome(t["id"], True, risky_truth)
    trust = ledger.get_trust()
    assert ledger.trust_value(trust, "application_form.income") < before
    assert ledger.trust_value(trust, "credit_bureau.credit_score") > before
    assert o["correct"] is False and o["attribution"]["cause"] == "evidence_error"
    assert "application_form.income" in [m["evidence"] for m in o["attribution"]["misleading_evidence"]]
    with pytest.raises(ValueError):
        feedback.record_outcome(t["id"], True, risky_truth)
