"""Populate a fresh demo: rounds of (decide -> outcomes arrive -> learn), then some pending.
Run: python -m app.seed"""
from . import feedback, ledger, risk_model
from .main import simulate_decisions


def seed(rounds=6, per_round=40, pending=15):
    ledger.reset()
    risk_model.reset()
    for _ in range(rounds):
        simulate_decisions(per_round)
        print(feedback.simulate_outcomes(per_round))
    simulate_decisions(pending)
    print(ledger.verify())


if __name__ == "__main__":
    seed()
