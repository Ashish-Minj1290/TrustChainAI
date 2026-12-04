"""Default-risk model: standardised logistic regression, so every prediction decomposes
exactly into per-feature log-odds contributions (no SHAP needed)."""
import os
import pickle

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .data_gen import history
from .ledger import db_path

# Age is deliberately not a model input (fairness); it is only used by policy rules.
FEATURES = ["debt_to_income", "loan_to_income", "credit_score", "employment_years"]
_model = None


def model_path():
    return os.path.join(os.path.dirname(os.path.abspath(db_path())), "model.pkl")  # lives next to the DB


def derive(f):
    return {"debt_to_income": round(f["debt"] / f["income"], 4),
            "loan_to_income": round(f["loan_amount"] / f["income"], 4)}


def vector(f):
    d = derive(f)
    return [d["debt_to_income"], d["loan_to_income"], f["credit_score"], f["employment_years"]]


def train(extra_rows=(), extra_labels=(), version=1):
    global _model
    rows, labels = history()
    X = np.array([vector(r) for r in rows] + [vector(r) for r in extra_rows])
    y = np.array(list(labels) + list(extra_labels))
    pipe = make_pipeline(StandardScaler(), LogisticRegression()).fit(X, y)
    _model = {"pipe": pipe, "version": version, "n_train": len(y)}
    with open(model_path(), "wb") as fh:
        pickle.dump(_model, fh)
    return _model


def get():
    global _model
    if _model is None:
        if os.path.exists(model_path()):
            with open(model_path(), "rb") as fh:
                _model = pickle.load(fh)
        else:
            train()
    return _model


def reset():
    global _model
    _model = None
    if os.path.exists(model_path()):
        os.remove(model_path())


def predict(f):
    m = get()
    scaler, lr = m["pipe"].named_steps["standardscaler"], m["pipe"].named_steps["logisticregression"]
    x = np.array([vector(f)])
    p = float(m["pipe"].predict_proba(x)[0, 1])
    contrib = scaler.transform(x)[0] * lr.coef_[0]
    contributions = sorted(
        ({"feature": n, "value": round(float(v), 4), "log_odds": round(float(c), 4),
          "pushes_toward": "default" if c > 0 else "repay"} for n, v, c in zip(FEATURES, x[0], contrib)),
        key=lambda d: -abs(d["log_odds"]))
    return p, contributions, {"intercept": round(float(lr.intercept_[0]), 4), "version": m["version"]}
