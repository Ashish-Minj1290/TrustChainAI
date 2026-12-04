"""Synthetic loan applicants: hidden ground truth + noisy, sometimes-lying sources.

shortcut: synthetic data, so outcomes can be simulated on demand; swap for a real
labelled dataset + real source connectors when one is available.
"""
import math
import uuid

import numpy as np

# Which fields each source reports. Order matters only for display.
SOURCES = {
    "application_form": ["income", "debt", "employment_years", "age", "loan_amount"],
    "credit_bureau": ["credit_score", "debt"],
    "bank_statements": ["income", "debt"],
    "employer_verification": ["income", "employment_years"],
    "kyc_registry": ["age", "identity_verified"],
}
# Chance a source is simply unavailable for an applicant.
MISSING_P = {"bank_statements": 0.12, "employer_verification": 0.25, "kyc_registry": 0.06}


def true_applicant(rng):
    income = float(rng.lognormal(math.log(5000), 0.45))
    return {
        "income": round(income, 2),
        "debt": round(income * rng.uniform(0.05, 0.65), 2),
        "credit_score": int(np.clip(rng.normal(680, 75), 300, 850)),
        "employment_years": round(float(min(rng.exponential(5), 40)), 1),
        "age": int(rng.integers(16, 71)),
        "loan_amount": round(income * rng.uniform(2, 26), -2),
        "identity_verified": bool(rng.random() > 0.03),
    }


def default_prob(t):
    """The hidden 'reality' the model must learn. Never exposed to the engine."""
    dti = t["debt"] / t["income"]
    lti = t["loan_amount"] / t["income"]
    z = -1.6 + 6 * (dti - 0.3) - 0.012 * (t["credit_score"] - 680) - 0.08 * t["employment_years"] + 0.06 * (lti - 15)
    return 1 / (1 + math.exp(-z))


def report(t, rng):
    """What each source *claims*. The application form is self-reported and often inflated."""
    inflate = rng.random() < 0.35
    out = {
        "application_form": {
            "income": round(t["income"] * (rng.uniform(1.15, 1.6) if inflate else rng.normal(1, 0.03)), 2),
            "debt": round(t["debt"] * rng.uniform(0.6, 1.0), 2),
            "employment_years": round(t["employment_years"] + (rng.uniform(0, 3) if inflate else 0), 1),
            "age": t["age"],
            "loan_amount": t["loan_amount"],
        },
        "credit_bureau": {
            "credit_score": int(np.clip(t["credit_score"] + rng.normal(0, 12), 300, 850)),
            "debt": round(t["debt"] * rng.normal(1, 0.05), 2),
        },
        "bank_statements": {
            "income": round(t["income"] * rng.normal(1, 0.06), 2),
            "debt": round(t["debt"] * rng.normal(1, 0.08), 2),
        },
        "employer_verification": {
            "income": round(t["income"] * rng.normal(1, 0.02), 2),
            "employment_years": t["employment_years"],
        },
        "kyc_registry": {"age": t["age"], "identity_verified": t["identity_verified"]},
    }
    for src, p in MISSING_P.items():
        if rng.random() < p:
            del out[src]
    return out


def generate(rng):
    t = true_applicant(rng)
    return {
        "applicant_id": uuid.uuid4().hex[:12],
        "sources": report(t, rng),
        "truth": t,
        "default": bool(rng.random() < default_prob(t)),
    }


def history(n=2000, seed=7):
    """Past, fully verified loans used to train the initial risk model."""
    rng = np.random.default_rng(seed)
    rows = [true_applicant(rng) for _ in range(n)]
    return rows, [bool(rng.random() < default_prob(r)) for r in rows]
