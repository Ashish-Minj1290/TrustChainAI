<div align="center">

# 🔗 TrustChain AI

### The loan decision engine that audits its own decisions

**Not just `APPROVE`. A receipt for every decision.**

[![Live demo](https://img.shields.io/badge/%E2%96%B6%20Live%20demo-trust--chain--ai--two.vercel.app-C6FF00?style=for-the-badge&labelColor=05060A)](https://trust-chain-ai-two.vercel.app/)

![Python](https://img.shields.io/badge/Python-3.12-2B5CFF?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-backend-2B5CFF?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-Vite-2B5CFF?style=flat-square&logo=react&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-risk%20model-2B5CFF?style=flat-square&logo=scikitlearn&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-hash--chained%20ledger-2B5CFF?style=flat-square&logo=sqlite&logoColor=white)
![Tests](https://img.shields.io/badge/tests-22%20passing-C6FF00?style=flat-square&labelColor=05060A)

[Live demo](https://trust-chain-ai-two.vercel.app/) · [User guide (PDF)](docs/TrustChain-AI-User-Guide.pdf) · [Run it locally](#-run-it-locally) · [API](#-api)

<br>

[![TrustChain AI in 22 seconds: a lie in the application is caught, the source trust drops, and a tampered ledger record is detected. Click for the full-quality video](docs/TrustChain-AI-brag.gif)](docs/TrustChain-AI-brag.mp4)

<sub>22-second demo. Click it for the full-quality MP4.</sub>

</div>

---

## 💡 What it does

TrustChain AI decides **APPROVE**, **REJECT** or **REFER** on a loan application. Every decision comes with a machine-readable, tamper-evident audit trail:

```
Evidence used → reasoning path → uncertainty → conflicting evidence → policy constraints → decision → post-decision outcome
```

It also learns from real outcomes. When a loan repays or defaults, the engine checks every source against the verified facts, works out *why* it was wrong (bad evidence or a model mistake), and updates how much it trusts each source. That trust feeds into every later decision's confidence.

> **Try it:** open the [live demo](https://trust-chain-ai-two.vercel.app/), load an applicant, click *Inflate stated income ×1.8*, then *Run decision*, and watch the engine flag the conflicting evidence.
>
> The backend runs on Render's free tier. If the first request is slow, it's waking up: give it about a minute.

## ✨ Highlights

| | |
|---|---|
| 🧾 **Full audit trail** | Seven stages per decision, from evidence to outcome, plus the raw JSON trace |
| 🕸️ **Evidence graph** | Every source claim, its trust, and where sources disagree |
| 🎯 **Calibrated confidence** | Model certainty × completeness × conflicts × source trust, checked against real accuracy |
| 🔒 **Tamper-evident ledger** | SHA-256 hash chain: edit one past record and verification fails at that entry |
| 📈 **Learns from outcomes** | Per-source trust, error attribution (bad evidence or model error), retraining |
| 🤖 **Model or AI mode** | A logistic-regression model or an LLM (Gemini, OpenRouter, Grok) decides; safety rules always run first |
| 📂 **Bring your own data** | CSV and Excel import, including the Kaggle Home Credit format |

## 📸 Screenshots

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/decide.jpg" alt="Decide page: five evidence sources for one applicant, editable, with scenario buttons and the decisions list"><br><sub><b>Decide</b>: edit what each source reports, then run the decision</sub></td>
    <td width="50%"><img src="docs/screenshots/audit.jpg" alt="Audit trail page: seven-stage audit chain, AI decision summary and the evidence graph with conflicts marked"><br><sub><b>Audit trail</b>: the seven-stage chain and the evidence graph</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/screenshots/graph.jpg" alt="Evidence graph close-up: sources, their claims with trust values, resolved features and the decision"><br><sub><b>Evidence graph</b>: claims that disagree are marked ≠</sub></td>
    <td width="50%"><img src="docs/screenshots/ai-vs-model.jpg" alt="Learning page: AI vs model accuracy, calibration chart and learning curve"><br><sub><b>Learning</b>: AI vs model accuracy, calibration and the learning curve</sub></td>
  </tr>
</table>

## ✅ How it meets the brief

| Requirement | Implementation |
|---|---|
| Identify evidence used | Every reported fact is an evidence item with `source`, `field`, `value`, `retrieved_at` and current `trust` ([evidence.py](backend/app/evidence.py)) |
| Track source provenance | Each resolved feature lists all candidate values, their sources, and how the value was chosen (trust-weighted mean, or the most trusted source for exact facts) |
| Detect conflicting evidence | Cross-source comparison with per-field tolerance and low/high/critical severity ([conflicts.py](backend/app/conflicts.py)). Critical conflicts force REFER |
| Estimate confidence | `model certainty × completeness × conflict factor × source trust`, then calibrated against observed accuracy ([confidence.py](backend/app/confidence.py)). Every factor is stored in the trace |
| Identify missing information | Missing sources, missing fields, and uncorroborated (single-source) fields. Lowers completeness, and a missing model input forces REFER |
| Machine-readable trace | One JSON trace per decision, appended to a **SHA-256 hash-chained ledger** in SQLite ([ledger.py](backend/app/ledger.py)). Editing any row breaks `verify()` |
| Compare predicted vs actual | `POST /api/outcomes` (or the outcome simulator) scores the prediction and the decision ([feedback.py](backend/app/feedback.py)) |
| Update future confidence | Beta(α,β) trust per *source field* (for example, `application_form.income`), plus a calibration table built from past outcomes. Model retraining on labelled outcomes |
| Error attribution | Re-runs the model on the verified facts. If it would then be right → **evidence error**, and the misleading evidence is named. If not → **model error**. Also lists the features that pushed toward the wrong answer (exact logistic-regression log-odds contributions) |

Decisions are **APPROVE / REJECT / REFER**. REFER means "a human should look": low confidence, a critical conflict, a missing model input, or a policy review rule.

## 🏗️ Architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/architecture-flow-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/architecture-flow-light.svg">
  <img alt="Animated TrustChain AI workflow: the React UI calls the FastAPI backend; the decision engine uses the risk model (or an LLM in AI mode) and appends every trace to the hash-chained SQLite ledger; the feedback loop records outcomes, updates source trust and retrains the model" src="docs/architecture-flow-dark.svg">
</picture>

*The animation walks through one decision in four steps: request, audit and decide, seal in the ledger, learn from outcomes. A static version is in [docs/architecture.svg](docs/architecture.svg).*

Inside the decision engine:

```
sources ─► evidence (+provenance, trust) ─► trust-weighted resolution ─► features
                │                                                        │
                ├─► conflict detection ─────────────┐                    ▼
                └─► missing-info analysis ──────────┤        risk model (logistic regression)
                                                    ▼                    │
                                         confidence (factors × calibration)
                                                    │
                                    policy rules (hard constraints, override model)
                                                    ▼
                               decision + trace ─► hash-chained ledger (SQLite)
                                                    ▲
   outcome ─► source audit vs verified facts ─► trust update ─► error attribution ─► calibration / retrain
```

**Data.** Synthetic applicants with a hidden ground truth. Five sources report on them, each with its own noise. The `application_form` is self-reported: it inflates income in about 35% of cases and under-reports debt. Bank statements, employer verification and KYC are sometimes unavailable. Every source starts at 80% trust, and the engine has to *learn* who to believe. Synthetic data is used on purpose, so that outcomes can be revealed on demand during a demo.

**Two decision modes**, picked on the Decide page:

- **Model-driven** (default): the logistic-regression risk model decides. Deterministic, reproducible from the trace, under 50 ms.
- **AI-driven**: an outside LLM (the provider chain below) reads the resolved evidence and makes the APPROVE / REJECT / REFER call. It is not shown the model's score, so it decides independently; the model's view is still recorded for comparison. Takes a few seconds and needs a provider key. The provider, model and the AI's exact reply are sealed into the ledger with the trace.

In both modes the guardrails run first and win: missing model inputs, a fired policy rule, a critical evidence conflict or low confidence settle the decision before the AI is asked. If the AI fails or returns no valid decision, nothing is recorded and the API returns an error; it never silently falls back to the model. *Simulate* always uses the model, so it doesn't spend free-tier AI quota.

The optional AI second opinion (below) is advisory in either mode and is never written to the ledger.

## 🚀 Run it locally

Requirements: Python 3.12+, Node 20+.

```bash
# backend
cd backend
python -m venv .venv
.venv/Scripts/activate            # Windows  (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
pytest                            # 22 tests
python -m app.seed                # demo data: 6 rounds of decide → outcomes → learn
uvicorn app.main:app --port 8000  # API docs at http://localhost:8000/docs

# frontend (second terminal)
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

### Optional: AI second opinion (Gemini, OpenRouter, Grok)

The Audit trail page has a *Get a second opinion* button. An outside AI model reviews the decision and streams back a verdict (agrees, disagrees with the decision it would make instead, or unsure), its reasons, and what a human should check. It sees only what was known at decision time, never the real outcome, so its verdict can later be compared with what actually happened. It is advisory: the decision is always made by TrustChain's own model and policy rules, and nothing the AI writes is stored in the ledger.

1. Copy `backend/.env.example` to `backend/.env` (git-ignored) and fill in at least one provider. A provider is used only when both its key and its model are set.
   - **Gemini** has a free tier: key from Google AI Studio.
   - **OpenRouter** has free models (their names end in `:free`): key from openrouter.ai, then pick a current free model. This is also the free route to Grok when OpenRouter lists a free Grok model.
   - **Grok direct (xAI)** needs prepaid credits; it has no free tier.
2. Restart the backend. Providers are tried in `LLM_PROVIDERS` order; one that fails or is rate-limited before answering falls through to the next.

Only the decision's audit-trail numbers are sent (no names), but these are outside services, and free tiers may use requests to improve their models. Decisions themselves stay under 50 ms; the review takes a few seconds and only runs when you click.

### Testing with your own data (CSV or Excel)

On the Decide page, *Import CSV / Excel* uploads a `.csv` or `.xlsx` file and runs a decision on each row, in the current mode (up to 1,000 rows in model mode, 20 in AI mode). Bad rows are skipped and listed with the reason; the rest still go through. The layout is detected from the header row:

| Layout | Columns | What happens |
|---|---|---|
| Home Credit | Kaggle `application_train` names: `AMT_INCOME_TOTAL`, `AMT_CREDIT`, `AMT_ANNUITY`, `DAYS_BIRTH`, `DAYS_EMPLOYED`, `EXT_SOURCE_1..3`, `TARGET` | Converted to monthly amounts and years; `EXT_SOURCE` (0–1) becomes a 300–850 score; the loan's annuity stands in for debt. The five sources are simulated around each row |
| Facts | `income, debt, credit_score, employment_years, age, loan_amount`, optional `identity_verified`, `default` | Same: one verified value per field, sources simulated around it |
| Sources | `source.field`, for example `credit_bureau.debt`, `employer_verification.income` | Real multi-source evidence, used exactly as given |

A label column (`default`, `actual_default` or `TARGET`; 1 = defaulted) is stored hidden and revealed by *Reveal outcomes*, so accuracy, trust and error attribution run on real results.

`datasets/home_credit_sample.xlsx` is a 500-row **synthetic** file in the Home Credit format, for trying the importer (`python -m app.sample_data [rows]` rebuilds it). The real data is at kaggle.com/competitions/home-credit-default-risk (login and accepting the competition rules required, no redistribution); upload `application_train.csv` as-is. Expect many REFERs on real Home Credit rows: their loans are often more than 24× monthly income, which policy rule P5 sends to a human, and the model was trained on synthetic data until you *Retrain*.

## ☁️ Deployment

The live demo runs as two services, both deployed from this repository:

| Part | Host | Settings |
|---|---|---|
| Frontend | [Vercel](https://trust-chain-ai-two.vercel.app/) | Root directory `frontend`, framework Vite. Env: `VITE_API_URL` = the Render backend URL |
| Backend | Render (Web Service) | Root directory `backend`. Build: `pip install -r requirements.txt`. Start: `python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Env: `PYTHON_VERSION=3.12.7`, `CORS_ORIGINS` = the Vercel URL, plus the AI provider keys from `.env.example` |

Render's free tier has no persistent disk, so the start command re-seeds the demo data on every restart.

## 🎬 Demo script (about 5 minutes)

1. **Decide.** Click *Load applicant*. Edit `application_form.income` to double it, then *Run decision*.
2. **Audit trail.** Optionally click *Get a second opinion* for an independent AI review. Walk through the evidence graph (claims that disagree are marked ≠ conflict; hover a feature to trace its evidence), then stages 1–6: evidence and trust, reasoning path and log-odds drivers, confidence factors, the conflict table, the policy rules, and the decision with its ledger hash. Open *Show machine-readable trace* to show the raw JSON.
3. **Learning & ledger.**
   - *Reveal outcomes*: ground truth arrives, sources are audited and trust updates.
   - *Source trust over time*: the self-reported fields of `application_form` drop while bureau and employer data rise.
   - *Calibration*: stated confidence compared with observed accuracy.
   - *Error attribution*: open a wrong decision. Stage 7 says whether bad evidence or the model caused the miss, and names the misleading evidence.
   - *Retrain model*: the model version goes up and is recorded in new traces.
   - *AI vs model accuracy*: on the applicants the AI decided, the AI's calls and the model's would-be calls are graded against the same real outcomes, with referrals counted separately.
4. **Tamper-evidence.** *Verify ledger* returns valid. *Tamper with a record* silently flips a past decision, and verification fails at that entry. *Reset demo data*, then `python -m app.seed` to restore.

## 🔌 API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/applicants/random` | New synthetic applicant (truth kept hidden server-side) |
| POST | `/api/decisions` | `{sources, applicant_id?, mode?: "model" \| "ai"}` → full decision trace |
| GET | `/api/decisions`, `/api/decisions/{id}` | List, or one trace plus its outcome |
| POST | `/api/outcomes` | `{decision_id, actual_default}` → scoring, source audit, attribution |
| POST | `/api/import?mode=&limit=` | Multipart `file` (.csv/.xlsx) → decide each row; returns counts and skipped rows |
| POST | `/api/simulate/decisions?n=`, `/api/simulate/outcomes?n=` | Demo drivers |
| POST | `/api/model/retrain` | Refit on history plus labelled outcomes |
| GET | `/api/stats` | Accuracy, learning curve, calibration, trust, errors |
| GET | `/api/ledger/verify` | Re-walk the hash chain |
| POST | `/api/demo/tamper`, `/api/demo/reset` | Demo only |

## ⚠️ Known limits (hackathon scope)

- Real data comes in by file upload only; live use needs real source connectors.
- No auth. The `/api/demo/*` endpoints are destructive; in the public demo anyone can tamper with or reset the data. Remove them before any real deployment.
- Calibration and stats rescan all outcomes on each request. That's fine for thousands of rows, but needs caching beyond that.
- The live demo's data resets whenever the Render backend restarts.

---

<div align="center">
<sub>Built for a hackathon AI track · <a href="https://trust-chain-ai-two.vercel.app/">Live demo</a> · <a href="docs/TrustChain-AI-User-Guide.pdf">User guide</a></sub>
</div>
