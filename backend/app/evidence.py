"""Evidence collection, provenance, trust-weighted resolution and the evidence graph."""
from .data_gen import SOURCES
from .ledger import now, trust_value

EXACT_FIELDS = {"age", "identity_verified"}  # facts, not estimates: take the most trusted source


def validate(sources):
    """Trust boundary: sources may come straight from a user-edited JSON form."""
    if not isinstance(sources, dict) or not sources:
        raise ValueError("sources must be a non-empty object")
    for src, fields in sources.items():
        if src not in SOURCES:
            raise ValueError(f"unknown source '{src}'")
        if not isinstance(fields, dict):
            raise ValueError(f"source '{src}' must map fields to values")
        for f, v in fields.items():
            if f not in SOURCES[src]:
                raise ValueError(f"source '{src}' does not report '{f}'")
            if f == "identity_verified":
                if not isinstance(v, bool):
                    raise ValueError("identity_verified must be true/false")
            elif isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
                raise ValueError(f"{src}.{f} must be a non-negative number")
            elif f == "income" and v == 0:
                raise ValueError(f"{src}.income must be positive")


def collect(sources, trust):
    ts = now()
    return [
        {"id": f"{src}.{f}", "source": src, "field": f, "value": v, "retrieved_at": ts,
         "trust": round(trust_value(trust, f"{src}.{f}"), 3)}
        for src, fields in sources.items() for f, v in fields.items()
    ]


def resolve(evidence):
    by_field = {}
    for e in evidence:
        by_field.setdefault(e["field"], []).append(e)
    out = {}
    for f, evs in by_field.items():
        cands = [{"source": e["source"], "value": e["value"], "trust": e["trust"]} for e in evs]
        best = max(evs, key=lambda e: e["trust"])
        if f in EXACT_FIELDS or len(evs) == 1:
            value, reason = best["value"], f"taken from most trusted source ({best['source']}, trust {best['trust']})"
        else:
            w = sum(e["trust"] for e in evs)
            value = round(sum(e["value"] * e["trust"] for e in evs) / w, 2)
            reason = f"trust-weighted mean of {len(evs)} sources"
        out[f] = {"value": value, "reason": reason, "candidates": cands,
                  "used_trust": round(sum(e["trust"] for e in evs) / len(evs), 3)}
    return out


def build_graph(evidence, resolved, conflicts, decision):
    nodes, edges = [], []
    for src in sorted({e["source"] for e in evidence}):
        nodes.append({"id": f"src:{src}", "type": "source", "label": src})
    for e in evidence:
        nodes.append({"id": f"ev:{e['id']}", "type": "evidence", "label": f"{e['field']} = {e['value']}", "trust": e["trust"]})
        edges.append({"from": f"src:{e['source']}", "to": f"ev:{e['id']}", "type": "reported"})
        edges.append({"from": f"ev:{e['id']}", "to": f"feat:{e['field']}", "type": "supports"})
    for f, r in resolved.items():
        nodes.append({"id": f"feat:{f}", "type": "feature", "label": f"{f} = {r['value']}"})
        edges.append({"from": f"feat:{f}", "to": "decision", "type": "input"})
    for c in conflicts:
        a, *rest = c["sources"]
        for b in rest:
            edges.append({"from": f"ev:{a['source']}.{c['field']}", "to": f"ev:{b['source']}.{c['field']}",
                          "type": "conflicts", "severity": c["severity"]})
    nodes.append({"id": "decision", "type": "decision", "label": decision})
    return {"nodes": nodes, "edges": edges}
