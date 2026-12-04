"""Confidence = explainable product of factors, then corrected by observed accuracy."""

DEFAULT_THRESHOLD = 0.35  # predicted P(default) at or above this => predict default
REFER_BELOW = 0.6         # confidence below this => send to a human
CONFLICT_PENALTY = {"low": 0.05, "high": 0.15, "critical": 0.3}
PRIOR_WEIGHT = 5          # how many observations before calibration outweighs the formula
BINS = 10


def factors(p, completeness, conflicts, used_trust):
    t = DEFAULT_THRESHOLD
    margin = (t - p) / t if p < t else (p - t) / (1 - t)
    return {
        "model_certainty": round(0.5 + 0.5 * margin, 4),
        "completeness": completeness,
        "conflict_factor": round(1 - min(0.6, sum(CONFLICT_PENALTY[c["severity"]] for c in conflicts)), 4),
        "source_trust": round(used_trust, 4),
    }


def raw(f):
    r = 1.0
    for v in f.values():
        r *= v
    return round(r, 4)


def bin_of(c):
    return min(int(c * BINS), BINS - 1)


def table(history):
    """history: list of (raw_confidence, correct). Returns per-bin observed accuracy."""
    bins = [{"bin": i, "lo": i / BINS, "hi": (i + 1) / BINS, "n": 0, "correct": 0} for i in range(BINS)]
    for c, ok in history:
        b = bins[bin_of(c)]
        b["n"] += 1
        b["correct"] += int(ok)
    for b in bins:
        b["accuracy"] = round(b["correct"] / b["n"], 4) if b["n"] else None
    return bins


def calibrate(r, history):
    b = table(history)[bin_of(r)]
    if not b["n"]:
        return r, {"bin": b["bin"], "n": 0, "observed_accuracy": None, "note": "no outcomes yet in this band"}
    # shrink observed accuracy toward the formula until enough outcomes accumulate
    cal = (b["correct"] + PRIOR_WEIGHT * r) / (b["n"] + PRIOR_WEIGHT)
    return round(cal, 4), {"bin": b["bin"], "n": b["n"], "observed_accuracy": b["accuracy"]}
