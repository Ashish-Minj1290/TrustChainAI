"""Outcome feedback: score the prediction, audit each source against verified facts,
attribute errors, and update source trust (which changes future confidence)."""
from . import ledger, risk_model
from .confidence import DEFAULT_THRESHOLD
from .engine import MODEL_INPUTS

# How far a source may be from the verified fact and still count as "accurate".
AUDIT_TOL = {"income": 0.1, "debt": 0.15, "credit_score": 0.05, "employment_years": 0.2,
             "age": 0.0, "loan_amount": 0.0, "identity_verified": 0.0}


def audit_sources(evidence, truth):
    out = []
    for e in evidence:
        t, v = truth[e["field"]], e["value"]
        err = (0.0 if v == t else 1.0) if isinstance(t, bool) else abs(v - t) / max(abs(t), 1)
        good = err <= AUDIT_TOL[e["field"]] + 1e-9
        ledger.bump_trust(e["id"], good)
        out.append({"evidence": e["id"], "reported": v, "verified": t, "rel_error": round(err, 4), "accurate": good})
    return out


def record_outcome(decision_id, actual_default, truth=None):
    trace = ledger.get("decision", decision_id)
    if trace is None:
        raise KeyError(decision_id)
    if ledger.get("outcome", decision_id):
        raise ValueError("outcome already recorded for this decision")

    r = trace["reasoning"]
    p = r["p_default"]
    predicted_default = None if p is None else p >= DEFAULT_THRESHOLD
    correct = None if p is None else predicted_default == actual_default
    decision = trace["decision"]["outcome"]
    decision_correct = None if decision == "REFER" else (decision == "REJECT") == actual_default
    audit = audit_sources(trace["evidence"], truth) if truth else []

    attribution = None
    if correct is False:
        wrong_way = "default" if predicted_default else "repay"
        misleading = [a for a in audit if not a["accurate"] and a["evidence"].split(".")[1] in MODEL_INPUTS]
        if truth:
            p_true, _, _ = risk_model.predict(truth)
            cause = "evidence_error" if (p_true >= DEFAULT_THRESHOLD) == actual_default else "model_error"
        else:
            p_true, cause = None, "unknown"
        attribution = {
            "cause": cause,
            "p_default_on_verified_facts": None if p_true is None else round(p_true, 4),
            "explanation": {
                "evidence_error": "With verified facts the model would have been right: misleading evidence caused the error.",
                "model_error": "Even with verified facts the model would be wrong: inherent outcome risk or model weakness (retraining addresses the latter).",
                "unknown": "No verified facts available, so the cause can't be separated.",
            }[cause],
            "misleading_evidence": misleading,
            "drivers_toward_wrong_answer": [c for c in r["contributions"] if c["pushes_toward"] == wrong_way][:3],
        }

    payload = {
        "decision_id": decision_id, "decision": decision, "actual_default": actual_default,
        "predicted_default": predicted_default, "p_default": p, "correct": correct,
        "decision_correct": decision_correct, "raw_confidence": trace["uncertainty"]["raw_confidence"],
        "confidence": trace["uncertainty"]["confidence"], "source_audit": audit, "attribution": attribution,
    }
    payload["ledger_hash"] = ledger.append("outcome", decision_id, payload)
    return payload


def simulate_outcomes(n=50):
    """Reveal the hidden ground truth for up to n pending decisions."""
    done = []
    for did in ledger.pending_decision_ids():
        if len(done) >= n:
            break
        trace = ledger.get("decision", did)
        truth, actual = ledger.get_truth(trace.get("applicant_id"))
        if actual is not None:  # imported real-evidence rows have a label but no verified facts
            done.append(record_outcome(did, actual, truth))
    ledger.snapshot_trust(len(ledger.all_of("outcome")))
    scored = [o for o in done if o["correct"] is not None]
    return {"resolved": len(done), "correct": sum(o["correct"] for o in scored),
            "accuracy": round(sum(o["correct"] for o in scored) / len(scored), 4) if scored else None}


def retrain():
    rows, labels = [], []
    for o in ledger.all_of("outcome"):
        trace = ledger.get("decision", o["decision_id"])
        if o["p_default"] is not None:
            rows.append({f: v["value"] for f, v in trace["reasoning"]["resolved_features"].items()})
            labels.append(o["actual_default"])
    m = risk_model.train(rows, labels, version=risk_model.get()["version"] + 1)
    return {"version": m["version"], "trained_on": m["n_train"], "from_outcomes": len(rows)}
