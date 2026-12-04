"""Cross-source conflict detection and missing-information analysis."""
from .data_gen import SOURCES

# Relative disagreement tolerated before two sources "conflict". 0 = must match exactly.
TOLERANCE = {"income": 0.2, "debt": 0.25, "credit_score": 0.05, "employment_years": 0.3,
             "age": 0.0, "loan_amount": 0.0, "identity_verified": 0.0}
REQUIRED = ["income", "debt", "credit_score", "employment_years", "age", "loan_amount", "identity_verified"]


def spread(values):
    if any(isinstance(v, bool) for v in values):
        return 0.0 if len(set(values)) == 1 else 1.0
    mid = sorted(values)[len(values) // 2]
    return (max(values) - min(values)) / max(abs(mid), 1)


def detect(evidence):
    by_field = {}
    for e in evidence:
        by_field.setdefault(e["field"], []).append(e)
    out = []
    for f, evs in by_field.items():
        if len(evs) < 2:
            continue
        s, tol = spread([e["value"] for e in evs]), TOLERANCE[f]
        if s <= tol:
            continue
        severity = "critical" if tol == 0 or s > 3 * tol else "high" if s > 2 * tol else "low"
        out.append({"field": f, "spread": round(s, 3), "tolerance": tol, "severity": severity,
                    "sources": [{"source": e["source"], "value": e["value"]} for e in evs]})
    return out


def missing(sources):
    reported = {f for fields in sources.values() for f in fields}
    counts = {}
    for fields in sources.values():
        for f in fields:
            counts[f] = counts.get(f, 0) + 1
    expected_pairs = sum(len(fs) for fs in SOURCES.values())
    present_pairs = sum(1 for s, fs in sources.items() for f in fs if f in SOURCES.get(s, []))
    return {
        "missing_sources": [s for s in SOURCES if s not in sources],
        "missing_fields": [f for f in REQUIRED if f not in reported],
        "uncorroborated_fields": sorted(f for f, n in counts.items() if n == 1),
        "completeness": round(present_pairs / expected_pairs, 3),
    }
