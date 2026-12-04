"""Pipeline: evidence -> reasoning -> uncertainty -> conflicts -> policy -> decision,
written to the ledger as one machine-readable trace."""
import uuid

from . import conflicts as cf
from . import confidence as conf
from . import evidence as ev
from . import explain, ledger, policy, risk_model

MODES = ("model", "ai")

MODEL_INPUTS = ["income", "debt", "loan_amount", "credit_score", "employment_years"]


def calibration_history():
    # shortcut: rescans all outcomes per decision; fine for thousands of rows, cache it beyond that
    return [(o["raw_confidence"], o["correct"]) for o in ledger.all_of("outcome") if o["correct"] is not None]


def decide(sources, applicant_id=None, mode="model", ai_decider=None):
    """mode="model": the risk model decides. mode="ai": an outside LLM decides from the evidence.
    Guardrails (missing inputs, policy, critical conflicts, low confidence) apply in both modes and run first."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    ev.validate(sources)
    trust = ledger.get_trust()
    evidence = ev.collect(sources, trust)
    resolved = ev.resolve(evidence)
    conflicts = cf.detect(evidence)
    missing = cf.missing(sources)
    features = {f: r["value"] for f, r in resolved.items()}
    decided_by = "guardrail"  # missing inputs, policy, critical conflict or low confidence settled it

    lacking = [f for f in MODEL_INPUTS if f not in features]
    if lacking:
        reasoning = {"resolved_features": resolved, "derived": None, "p_default": None,
                     "note": f"model not run: missing {lacking}"}
        uncertainty = {"confidence": 0.0, "raw_confidence": 0.0, "factors": None, "calibration": None, "missing_info": missing}
        pol = {"rules": [], "fired": [], "effect": "REFER"}
        outcome, reason = "REFER", f"Cannot assess risk without {', '.join(lacking)}"
    else:
        derived = risk_model.derive(features)
        p, contributions, meta = risk_model.predict(features)
        predicts_default = p >= conf.DEFAULT_THRESHOLD
        used_trust = sum(resolved[f]["used_trust"] for f in MODEL_INPUTS) / len(MODEL_INPUTS)
        factors = conf.factors(p, missing["completeness"], conflicts, used_trust)
        raw = conf.raw(factors)
        calibrated, calib = conf.calibrate(raw, calibration_history())
        reasoning = {
            "resolved_features": resolved, "derived": derived, "p_default": round(p, 4),
            "threshold": conf.DEFAULT_THRESHOLD, "model": meta, "contributions": contributions,
            "model_says": "REJECT" if predicts_default else "APPROVE",
            "path": [
                f"Resolved {len(resolved)} features from {len(evidence)} evidence items across {len(sources)} sources",
                f"Debt-to-income {derived['debt_to_income']:.2f}, loan-to-income {derived['loan_to_income']:.1f}x monthly",
                f"Model P(default) = {p:.2%} vs threshold {conf.DEFAULT_THRESHOLD:.0%}; "
                f"strongest driver: {contributions[0]['feature']} (toward {contributions[0]['pushes_toward']})",
            ],
        }
        uncertainty = {"confidence": calibrated, "raw_confidence": raw, "factors": factors,
                       "calibration": calib, "missing_info": missing}
        pol = policy.evaluate(features, derived)
        critical = [c["field"] for c in conflicts if c["severity"] == "critical"]
        if pol["effect"] == "REJECT":
            outcome, reason = "REJECT", f"Policy {', '.join(pol['fired'])} requires rejection"
        elif pol["effect"] == "REFER":
            outcome, reason = "REFER", f"Policy {', '.join(pol['fired'])} requires human review"
        elif critical:
            outcome, reason = "REFER", f"Critical evidence conflict on {', '.join(critical)}"
        elif calibrated < conf.REFER_BELOW:
            outcome, reason = "REFER", f"Confidence {calibrated:.0%} below {conf.REFER_BELOW:.0%} — needs a human"
        elif mode == "ai":
            ai = (ai_decider or explain.ai_decide)(explain.decision_facts(resolved, derived, conflicts, missing))
            reasoning["ai"] = ai  # provider, model and the exact reply go into the ledger with the trace
            reasoning["path"].append(f"AI ({ai['provider']} · {ai['model']}) decided {ai['decision']}; "
                                     f"the model alone would have said {reasoning['model_says']}")
            outcome, reason, decided_by = ai["decision"], f"AI decision: {ai['reason']}" if ai["reason"] else "AI decision", "ai"
        else:
            outcome, reason, decided_by = reasoning["model_says"], f"Model recommendation with {calibrated:.0%} confidence", "model"

    decision_id = uuid.uuid4().hex[:12]
    trace = {
        "id": decision_id, "applicant_id": applicant_id, "created_at": ledger.now(),
        "evidence": evidence, "reasoning": reasoning, "uncertainty": uncertainty,
        "conflicts": conflicts, "policy": pol, "decision": {"outcome": outcome, "reason": reason, "mode": mode,
                     "decided_by": decided_by},
        "graph": ev.build_graph(evidence, resolved, conflicts, outcome),
    }
    trace["ledger_hash"] = ledger.append("decision", decision_id, trace)
    return trace
