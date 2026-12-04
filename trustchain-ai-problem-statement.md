# TrustChain AI: Self-Auditing AI Decision Engine

## Problem Statement

AI systems can generate answers and decisions, but determining how trustworthy a specific decision is remains difficult.

Build an AI system that does not merely produce:

```text
Decision: APPROVE
```

but produces an internal technical audit trail:

```text
Evidence used
→ reasoning path
→ uncertainty
→ conflicting evidence
→ policy constraints
→ decision
→ post-decision outcome
```

## Challenge

Develop an AI decision engine capable of automatically auditing its own decisions and learning from post-decision outcomes.

The system should:

- Identify evidence used
- Track source provenance
- Detect conflicting evidence
- Estimate confidence
- Identify missing information
- Generate a machine-readable decision trace
- Compare predicted outcome with actual outcome
- Update future decision confidence

## Expected Output

A working AI decision system with:

- Decision engine
- Evidence graph
- Confidence mechanism
- Audit trail
- Outcome feedback
- Error attribution

---

## Proposed Solution: TrustChain AI

TrustChain AI is a loan decision engine that audits every decision it makes and learns from what happens afterwards. It decides **APPROVE**, **REJECT** or **REFER** (a human should look), and every decision comes with a JSON audit trail that is sealed into a tamper-evident ledger.

### How it works

1. **Evidence in.** Five sources report on each applicant: the application form (self-reported), credit bureau, bank statements, employer verification and the KYC registry. Every reported fact becomes an evidence item with its source, field, value, time and the current trust in that source.
2. **Resolve and check.** Numeric facts are resolved with a trust-weighted mean, and exact facts take the value from the most trusted source. Sources that disagree beyond a per-field tolerance are flagged as low, high or critical conflicts. Missing sources, missing fields and facts backed by only one source are listed.
3. **Decide.** A logistic-regression risk model estimates the probability of default from debt-to-income, loan-to-income, credit score and years employed. In optional AI mode, an outside LLM (Gemini, OpenRouter or Grok) makes the call from the evidence instead. Guardrails always run first and win: policy rules (age under 18, debt-to-income over 60% and score under 500 mean REJECT; unverified identity and a loan over 24× monthly income mean REFER), critical conflicts, missing model inputs and low confidence.
4. **Confidence.** Confidence = model certainty × completeness × conflict factor × source trust, then calibrated against the accuracy actually observed at that confidence level.
5. **Audit trail.** The full trace (evidence, reasoning path with log-odds drivers, uncertainty, conflicts, policy checks, decision) is appended to a SHA-256 hash-chained SQLite ledger. Editing any past record breaks verification at that entry.
6. **Learn from outcomes.** When a loan repays or defaults, the engine scores the prediction, checks every source against the verified facts and updates a Beta(α, β) trust score per source field. It attributes each error to **bad evidence** (the model would have been right on the true facts, and the misleading source is named) or a **model error**. Calibration updates, and the model can be retrained on labelled outcomes.

### How it meets each requirement

| Requirement | TrustChain AI |
|---|---|
| Identify evidence used | Evidence items with source, field, value, timestamp and trust |
| Track source provenance | Each resolved feature lists every candidate value, its source and how the value was chosen |
| Detect conflicting evidence | Cross-source comparison with per-field tolerances and severity levels; critical conflicts force REFER |
| Estimate confidence | Factor-based confidence, calibrated against observed accuracy |
| Identify missing information | Missing sources, missing fields and single-source facts lower completeness; a missing model input forces REFER |
| Machine-readable decision trace | One JSON trace per decision in a hash-chained ledger |
| Compare predicted vs actual outcome | Outcome API and simulator score every decision |
| Update future decision confidence | Per-source trust, calibration table and model retraining |

### Delivered

- **Decision engine:** FastAPI backend with model-driven and AI-driven modes
- **Evidence graph:** interactive graph from sources to features, with conflicts marked
- **Confidence mechanism:** factor breakdown and calibration chart
- **Audit trail:** seven-stage view per decision, raw JSON trace and ledger verification
- **Outcome feedback:** reveal outcomes, source trust over time and a learning curve
- **Error attribution:** evidence error or model error, with the misleading evidence named
- **Data import:** CSV and Excel upload, including the Kaggle Home Credit format
