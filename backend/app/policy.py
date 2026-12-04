"""Hard policy constraints. These override the model; every evaluation is recorded."""

RULES = [
    ("P1", "Applicant must be at least 18", lambda f, d: f.get("age", 0) < 18, "REJECT"),
    ("P2", "Debt-to-income must not exceed 60%", lambda f, d: d["debt_to_income"] > 0.6, "REJECT"),
    ("P3", "Credit score must be at least 500", lambda f, d: f.get("credit_score", 0) < 500, "REJECT"),
    ("P4", "Identity must be verified by KYC", lambda f, d: f.get("identity_verified") is not True, "REFER"),
    ("P5", "Loans above 24x monthly income need manual review", lambda f, d: d["loan_to_income"] > 24, "REFER"),
]


def evaluate(features, derived):
    results = [{"id": rid, "rule": text, "fired": bool(test(features, derived)), "effect": effect}
               for rid, text, test, effect in RULES]
    fired = [r for r in results if r["fired"]]
    effect = "REJECT" if any(r["effect"] == "REJECT" for r in fired) else "REFER" if fired else None
    return {"rules": results, "fired": [r["id"] for r in fired], "effect": effect}
