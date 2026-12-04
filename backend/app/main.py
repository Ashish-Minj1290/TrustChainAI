import os
from collections import Counter
from typing import Literal

import numpy as np
from fastapi import APIRouter, FastAPI, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from . import confidence as conf
from . import data_gen, engine, explain, feedback, importer, ledger, risk_model

explain.load_env_file()  # AI provider keys from backend/.env, if present

app = FastAPI(title="TrustChain AI", description="Self-auditing loan decision engine")
# The frontend is hosted separately (Vercel). CORS_ORIGINS: comma-separated allowed origins, e.g. https://your-app.vercel.app
app.add_middleware(CORSMiddleware, allow_methods=["*"], allow_headers=["*"],
                   allow_origins=[o.strip().rstrip("/") for o in os.environ.get("CORS_ORIGINS", "*").split(",") if o.strip()])
api = APIRouter(prefix="/api")
_rng = np.random.default_rng()


class DecisionIn(BaseModel):
    sources: dict
    applicant_id: str | None = None
    mode: Literal["model", "ai"] = "model"


class OutcomeIn(BaseModel):
    decision_id: str
    actual_default: bool


def new_applicant():
    a = data_gen.generate(_rng)
    ledger.save_truth(a["applicant_id"], a["truth"], a["default"])  # hidden; only the simulator reads it
    return {"applicant_id": a["applicant_id"], "sources": a["sources"]}


@api.get("/applicants/random")
def random_applicant():
    return new_applicant()


@api.post("/decisions")
def create_decision(body: DecisionIn):
    try:
        return engine.decide(body.sources, body.applicant_id, body.mode)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except LookupError as e:  # AI mode with no provider configured; nothing is recorded
        raise HTTPException(503, str(e))
    except RuntimeError as e:  # AI mode and every provider failed or gave no valid decision; nothing is recorded
        raise HTTPException(502, f"AI decision failed, nothing was recorded: {e}")


@api.post("/simulate/decisions")
def simulate_decisions(n: int = 30):
    n = max(1, min(n, 500))
    out = Counter(engine.decide(**new_applicant())["decision"]["outcome"] for _ in range(n))
    return {"created": n, "by_decision": out}


@api.post("/import")
def import_file(file: UploadFile, mode: Literal["model", "ai"] = "model", limit: int = 100):
    """Decide on up to `limit` rows of an uploaded .csv or .xlsx. Bad rows are skipped and listed."""
    try:
        return importer.run(file.filename, file.file, mode, limit)
    except ValueError as e:  # unreadable file or unrecognised columns; rows decided before the error stay
        raise HTTPException(422, str(e))
    except LookupError as e:
        raise HTTPException(503, str(e))


@api.get("/decisions")
def list_decisions():
    outcomes = {o["decision_id"]: o for o in ledger.all_of("outcome")}
    rows = []
    for d in reversed(ledger.all_of("decision")):
        o = outcomes.get(d["id"])
        rows.append({"id": d["id"], "created_at": d["created_at"], "decision": d["decision"]["outcome"],
                     "confidence": d["uncertainty"]["confidence"], "p_default": d["reasoning"]["p_default"],
                     "conflicts": len(d["conflicts"]), "policy_fired": d["policy"]["fired"],
                     "mode": d["decision"].get("mode", "model"),
                     "status": "resolved" if o else "pending",
                     "actual_default": o["actual_default"] if o else None,
                     "correct": o["correct"] if o else None})
    return rows


@api.get("/decisions/{decision_id}")
def get_decision(decision_id: str):
    d = ledger.get("decision", decision_id)
    if not d:
        raise HTTPException(404, "decision not found")
    d["outcome"] = ledger.get("outcome", decision_id)  # stage 7: post-decision outcome
    d["decision"]["decided_by"] = decider(d)  # response only; the sealed ledger record is untouched
    return d


@api.post("/decisions/{decision_id}/review")
def review_decision(decision_id: str):
    """Streams an advisory AI second opinion (verdict line, then reasons) from the first working provider."""
    d = get_decision(decision_id)
    try:
        provider, model, text = explain.review(d)
    except LookupError as e:  # no provider keys set
        raise HTTPException(503, str(e))
    except RuntimeError as e:  # every configured provider failed before sending text
        raise HTTPException(502, f"All AI providers failed: {e}")
    return StreamingResponse(text, media_type="text/plain; charset=utf-8",
                             headers={"X-AI-Provider": provider, "X-AI-Model": model, "Cache-Control": "no-cache"})


@api.post("/outcomes")
def post_outcome(body: OutcomeIn):
    d = ledger.get("decision", body.decision_id)
    if not d:
        raise HTTPException(404, "decision not found")
    truth, _ = ledger.get_truth(d.get("applicant_id"))  # verified facts, if the applicant came from the simulator
    try:
        out = feedback.record_outcome(body.decision_id, body.actual_default, truth)
    except ValueError as e:
        raise HTTPException(409, str(e))
    ledger.snapshot_trust(len(ledger.all_of("outcome")))
    return out


@api.post("/simulate/outcomes")
def simulate_outcomes(n: int = 50):
    return feedback.simulate_outcomes(max(1, min(n, 500)))


@api.post("/model/retrain")
def retrain():
    return feedback.retrain()


@api.get("/ledger/verify")
def verify():
    return ledger.verify()


@api.post("/demo/tamper")
def tamper():
    seq = ledger.tamper_one()
    if seq is None:
        raise HTTPException(404, "no decisions to tamper with")
    return {"tampered_seq": seq, "verify": ledger.verify()}


@api.post("/demo/reset")
def reset():
    ledger.reset()
    risk_model.reset()
    return {"ok": True}


def decider(d):
    """Who made the call. Records from before modes existed lack the field; the engine only ever wrote
    "Model recommendation..." when the model decided, so anything else there was a guardrail."""
    dec = d["decision"]
    return dec.get("decided_by") or ("model" if dec["reason"].startswith("Model recommendation") else "guardrail")


def call_correct(call, actual_default):
    """APPROVE is right when the loan repaid, REJECT when it defaulted; REFER is not graded."""
    return None if call == "REFER" else (call == "REJECT") == actual_default


def score(calls):
    """calls: [(call, actual_default)] -> counts and accuracy over graded (non-REFER) calls."""
    graded = [c for c in (call_correct(call, d) for call, d in calls) if c is not None]
    return {"resolved": len(calls), "graded": len(graded), "correct": sum(graded),
            "referred": len(calls) - len(graded),
            "accuracy": round(sum(graded) / len(graded), 4) if graded else None}


def ai_vs_model(decisions, outcomes):
    by_id = {d["id"]: d for d in decisions}
    resolved = [(by_id[o["decision_id"]], o["actual_default"]) for o in outcomes if o["decision_id"] in by_id]
    ai = [(d, y) for d, y in resolved if decider(d) == "ai"]
    disagreed = [(d, y) for d, y in ai if d["decision"]["outcome"] != d["reasoning"]["model_says"]]
    return {
        # same applicants, both calls graded against the real outcome: the fair comparison
        "head_to_head": {
            "ai": score([(d["decision"]["outcome"], y) for d, y in ai]),
            "model": score([(d["reasoning"]["model_says"], y) for d, y in ai]),
            "disagreed": len(disagreed),
            "ai_right_when_disagreed": sum(call_correct(d["decision"]["outcome"], y) is True for d, y in disagreed),
            "model_right_when_disagreed": sum(call_correct(d["reasoning"]["model_says"], y) is True for d, y in disagreed),
            "ai_referred_when_disagreed": sum(d["decision"]["outcome"] == "REFER" for d, y in disagreed),
        },
        # every resolved decision by who actually made it (records from before modes existed were the model)
        "by_decider": {who: score([(d["decision"]["outcome"], y) for d, y in resolved
                                   if decider(d) == who])
                       for who in ("ai", "model", "guardrail")},
    }


@api.get("/stats")
def stats():
    decisions, outcomes = ledger.all_of("decision"), ledger.all_of("outcome")
    scored = [o for o in outcomes if o["correct"] is not None]
    window = 25
    curve = [{"resolved": i + 1, "accuracy": round(sum(o["correct"] for o in scored[max(0, i - window + 1): i + 1])
                                                    / min(i + 1, window), 4)} for i in range(len(scored)) if i + 1 >= 10]  # skip the noisy first few
    trust = ledger.get_trust()
    wrong = [o for o in scored if not o["correct"]]
    decided = [o for o in outcomes if o["decision_correct"] is not None]
    return {
        "decisions": len(decisions), "resolved": len(outcomes), "pending": len(decisions) - len(outcomes),
        "by_decision": Counter(d["decision"]["outcome"] for d in decisions),
        "model_accuracy": round(sum(o["correct"] for o in scored) / len(scored), 4) if scored else None,
        "decision_accuracy": round(sum(o["decision_correct"] for o in decided) / len(decided), 4) if decided else None,
        "model": {"version": risk_model.get()["version"], "trained_on": risk_model.get()["n_train"]},
        "learning_curve": curve,
        "calibration": {
            "raw": conf.table([(o["raw_confidence"], o["correct"]) for o in scored]),
            "calibrated": conf.table([(o["confidence"], o["correct"]) for o in scored]),
        },
        "trust": sorted(({"key": k, "source": k.split(".")[0], "field": k.split(".")[1],
                          "trust": round(ledger.trust_value(trust, k), 4), "observations": int(a + b - sum(ledger.DEFAULT_TRUST))}
                         for k, (a, b) in trust.items()), key=lambda t: t["trust"]),
        "trust_history": ledger.trust_history(),
        "ai_vs_model": ai_vs_model(decisions, outcomes),
        "error_causes": Counter(o["attribution"]["cause"] for o in wrong),
        "recent_errors": [{"decision_id": o["decision_id"], "decision": o["decision"], "p_default": o["p_default"],
                           "actual_default": o["actual_default"], "cause": o["attribution"]["cause"],
                           "misleading": [m["evidence"] for m in o["attribution"]["misleading_evidence"]]}
                          for o in wrong[-15:][::-1]],
    }


app.include_router(api)

