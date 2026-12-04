import io

import numpy as np
import pytest

from app import feedback, importer, ledger, risk_model, sample_data


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("TRUSTCHAIN_DB", str(tmp_path / "t.db"))
    risk_model.reset()
    yield


def csv_file(text):
    return io.BytesIO(text.strip().encode("utf-8"))


def test_facts_csv_skips_bad_rows_and_hides_labels_until_reveal():
    f = csv_file("""
income,debt,credit_score,employment_years,age,loan_amount,default
6000,1200,720,6,35,60000,0
5000,,700,3,40,40000,1
abc,100,700,3,40,40000,0
4000,3500,520,0.5,22,90000,1
""")
    out = importer.run("loans.csv", f, rng=np.random.default_rng(1))
    assert (out["layout"], out["rows_read"], out["decided"], out["with_outcome_labels"]) == ("facts", 4, 2, 2)
    assert [e["row"] for e in out["errors"]] == [3, 4] and "missing debt" in out["errors"][0]["error"]
    assert ledger.all_of("outcome") == []  # labels stay hidden
    assert feedback.simulate_outcomes(10)["resolved"] == 2


def test_home_credit_excel_round_trips_to_the_original_facts(tmp_path):
    path = sample_data.write(str(tmp_path / "hc.xlsx"), n=5)
    t = sample_data.true_applicant(np.random.default_rng(11))  # first row's hidden facts
    with open(path, "rb") as fh:
        out = importer.run("hc.xlsx", fh, rng=np.random.default_rng(2))
    assert (out["layout"], out["decided"], out["with_outcome_labels"]) == ("home_credit", 5, 5)
    truth, _ = ledger.get_truth(ledger.get("decision", out["decision_ids"][0])["applicant_id"])
    assert truth["credit_score"] == t["credit_score"] and truth["age"] == t["age"]
    assert truth["income"] == pytest.approx(t["income"]) and truth["loan_amount"] == t["loan_amount"]


def test_source_columns_are_used_as_real_evidence_and_can_be_revealed():
    f = csv_file("""
application_form.income,application_form.loan_amount,application_form.age,application_form.debt,credit_bureau.credit_score,credit_bureau.debt,employer_verification.income,employer_verification.employment_years,kyc_registry.age,kyc_registry.identity_verified,TARGET
9000,60000,35,800,710,1500,6000,5,35,yes,1
""")
    out = importer.run("real.csv", f)
    assert (out["layout"], out["decided"]) == ("sources", 1)
    trace = ledger.get("decision", out["decision_ids"][0])
    assert trace["conflicts"]  # the form's income disagrees with the employer's
    assert feedback.simulate_outcomes(5)["resolved"] == 1


def test_unusable_files_are_rejected_with_a_reason():
    with pytest.raises(ValueError, match="csv or .xlsx"):
        importer.run("loans.xls", io.BytesIO(b"x"))
    with pytest.raises(ValueError, match="unrecognised columns"):
        importer.run("loans.csv", csv_file("name,city\nA,B"))
    with pytest.raises(ValueError, match="no data rows"):
        importer.run("loans.csv", csv_file("income,debt"))
    with pytest.raises(ValueError, match="Excel"):
        importer.run("loans.xlsx", io.BytesIO(b"not a zip"))


def test_row_limit_is_capped_per_mode():
    rows = "\n".join(["income,debt,credit_score,employment_years,age,loan_amount"] + ["6000,1200,720,6,35,60000"] * 5)
    assert importer.run("x.csv", csv_file(rows), limit=3)["rows_read"] == 3
    ai = lambda facts: {"provider": "t", "model": "t", "decision": "APPROVE", "reason": "ok", "raw": "{}"}
    assert importer.run("x.csv", csv_file(rows), mode="ai", limit=10**6, ai_decider=ai)["row_limit"] == importer.MAX_ROWS["ai"]
