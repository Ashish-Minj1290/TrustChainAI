"""AI second-opinion review of a decision, written by an external LLM. Advisory only:
the decision, its trace and the ledger are never changed by anything here.

Gemini, OpenRouter and xAI (Grok) all speak the OpenAI chat-completions protocol, so one
streaming client covers all three. Providers are tried in LLM_PROVIDERS order; one without
both an API key and a model set is skipped, and one that fails before sending any text
falls through to the next.
"""
import json
import os
from pathlib import Path

import httpx

PROVIDERS = {
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai/chat/completions", "GEMINI_API_KEY", "GEMINI_MODEL"),
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"),
    "grok": ("https://api.x.ai/v1/chat/completions", "XAI_API_KEY", "XAI_MODEL"),
}
TIMEOUT = httpx.Timeout(15.0, connect=5.0)  # a provider silent this long gives way to the next one


def load_env_file(path=Path(__file__).resolve().parent.parent / ".env"):
    """Minimal .env reader (KEY=VALUE lines) so keys live outside the code; real env vars win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.strip().partition("=")
        if sep and key and not key.startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def configured():
    """(name, url, key, model) for each usable provider, in LLM_PROVIDERS order."""
    order = os.environ.get("LLM_PROVIDERS", "gemini,openrouter,grok")
    out = []
    for name in (n.strip().lower() for n in order.split(",") if n.strip()):
        if name not in PROVIDERS:
            continue
        url, key_var, model_var = PROVIDERS[name]
        key, model = os.environ.get(key_var), os.environ.get(model_var)
        if key and model:
            out.append((name, url, key, model))
    return out


def facts(trace):
    """What was known at decision time: numbers and labels only, no personal data. The real outcome is
    left out on purpose, so the second opinion cannot use hindsight."""
    r, u, d = trace["reasoning"], trace["uncertainty"], trace["decision"]
    return {
        "decision": d["outcome"], "stated_reason": d["reason"],
        "resolved_features": {k: f["value"] for k, f in (r.get("resolved_features") or {}).items()},
        "derived": r.get("derived"),
        "model_recommendation": r.get("model_says"), "p_default": r.get("p_default"), "threshold": r.get("threshold"),
        "top_drivers": [{k: c[k] for k in ("feature", "value", "log_odds", "pushes_toward") if k in c}
                        for c in (r.get("contributions") or [])[:4]],
        "calibrated_confidence": u.get("confidence"),
        "missing_sources": u["missing_info"]["missing_sources"], "missing_fields": u["missing_info"]["missing_fields"],
        "conflicts": [{"field": c["field"], "severity": c["severity"],
                       "claims": {s["source"]: s["value"] for s in c["sources"]}} for c in trace["conflicts"]],
        "policy_rules_fired": trace["policy"].get("fired", []),
    }


def messages(trace):
    return [
        {"role": "system", "content": (
            "You are an independent second-opinion reviewer of automated loan decisions (APPROVE, REJECT or "
            "REFER, where REFER means a human must look). Judge whether the decision is sound given ONLY the "
            "JSON facts. Do not invent numbers, rules or reasons. "
            "Line 1 must be exactly 'VERDICT: AGREE', 'VERDICT: DISAGREE' or 'VERDICT: UNSURE', then ' - ' and one "
            "sentence; if you disagree, name the decision you would make. Then 2 short paragraphs, under 150 words "
            "in total: 1) the strongest reasons for your verdict; 2) what a human reviewer should check (conflicts, "
            "missing data, borderline numbers). Plain English, no headings, no markdown, no advice to the applicant.")},
        {"role": "user", "content": json.dumps(facts(trace))},
    ]


def _stream(client, url, key, model, msgs):
    """Yield text deltas from an OpenAI-compatible SSE stream."""
    req = client.build_request("POST", url, headers={"Authorization": f"Bearer {key}"},
                               json={"model": model, "messages": msgs, "stream": True, "temperature": 0.2})
    resp = client.send(req, stream=True)
    try:
        if resp.status_code != 200:
            resp.read()
            raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:200]}")
        for line in resp.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                return
            chunk = json.loads(data)
            if "error" in chunk:
                raise RuntimeError(str(chunk["error"])[:200])
            choices = chunk.get("choices") or [{}]
            text = (choices[0].get("delta") or {}).get("content")
            if text:
                yield text
    finally:
        resp.close()


def first_working(chain, open_stream):
    """Try providers in order until one yields its first piece of text.
    Returns (name, model, first_text, rest_iterator) or raises RuntimeError listing every failure."""
    errors = []
    for name, url, key, model in chain:
        it = open_stream(url, key, model)
        try:
            first = next(it)
        except StopIteration:
            errors.append(f"{name}: empty response")
            continue
        except Exception as e:  # network, auth, rate limit: fall through to the next provider
            errors.append(f"{name}: {e}")
            continue
        return name, model, first, it
    raise RuntimeError("; ".join(errors) or "no providers configured")


def review(trace):
    """Returns (provider, model, text_iterator). The first chunk is already received, so a failure
    before any text falls back to the next provider instead of streaming an error."""
    chain = configured()
    if not chain:
        raise LookupError("No AI provider configured. Set GEMINI_API_KEY + GEMINI_MODEL, OPENROUTER_API_KEY + "
                          "OPENROUTER_MODEL, or XAI_API_KEY + XAI_MODEL in backend/.env (see backend/.env.example).")
    client = httpx.Client(timeout=TIMEOUT)
    msgs = messages(trace)
    try:
        name, model, first, rest = first_working(chain, lambda url, key, model: _stream(client, url, key, model, msgs))
    except Exception:
        client.close()
        raise

    def text():
        try:
            yield first
            yield from rest
        except Exception as e:  # mid-stream drop: keep what arrived, say it was cut off
            yield f"\n\n[Review cut off: {e}]"
        finally:
            client.close()
    return name, model, text()


# ---------- AI-driven decisions ----------
DECISIONS = ("APPROVE", "REJECT", "REFER")


def decision_facts(resolved, derived, conflicts, missing):
    """Evidence only. The risk model's score is left out so the AI decides independently, not by copying it."""
    return {
        "features": {k: {"value": f["value"], "source_trust": round(f["used_trust"], 2), "how_resolved": f["reason"]}
                     for k, f in resolved.items()},
        "derived": derived,
        "conflicts": [{"field": c["field"], "severity": c["severity"],
                       "claims": {s["source"]: s["value"] for s in c["sources"]}} for c in conflicts],
        "missing_sources": missing["missing_sources"], "missing_fields": missing["missing_fields"],
    }


DECIDE_PROMPT = (
    "You are the credit officer for consumer loans. Decide this application using ONLY the JSON evidence: "
    "income, debt and loan_amount are monthly-income/monthly-debt/total-loan figures; source_trust is how reliable "
    "the reporting source has proven (0-1). Choose APPROVE (likely to repay), REJECT (likely to default) or REFER "
    "(a human should decide: weak, conflicting or borderline evidence). Reply with ONLY a JSON object, no markdown: "
    '{"decision": "APPROVE|REJECT|REFER", "reason": "<one or two sentences citing the evidence>"}')


def parse_decision(text):
    """Pull {"decision", "reason"} out of the model's reply; tolerates code fences and stray prose."""
    start, end = text.find("{"), text.rfind("}")
    try:
        obj = json.loads(text[start:end + 1]) if start != -1 and end > start else {}
    except ValueError:
        obj = {}
    decision = str(obj.get("decision", "")).strip().upper()
    if decision not in DECISIONS:
        raise RuntimeError(f"AI reply had no valid decision: {text[:200]!r}")
    return decision, str(obj.get("reason") or "").strip()


def ai_decide(facts_json):
    """Returns {"provider", "model", "decision", "reason", "raw"}; raises LookupError (no provider) or RuntimeError."""
    chain = configured()
    if not chain:
        raise LookupError("AI-driven mode needs an AI provider. Set one in backend/.env (see backend/.env.example).")
    msgs = [{"role": "system", "content": DECIDE_PROMPT}, {"role": "user", "content": json.dumps(facts_json)}]
    with httpx.Client(timeout=TIMEOUT) as client:
        name, model, first, rest = first_working(chain, lambda url, key, model: _stream(client, url, key, model, msgs))
        raw = first + "".join(rest)
    decision, reason = parse_decision(raw)
    return {"provider": name, "model": model, "decision": decision, "reason": reason, "raw": raw}
