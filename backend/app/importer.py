"""Bulk import: run decisions on applicants from an uploaded CSV or Excel (.xlsx) file.

The layout is detected from the header row:
- "sources": columns named source.field (e.g. credit_bureau.debt). Real evidence, used as-is.
- "home_credit": Kaggle Home Credit application_train columns (AMT_INCOME_TOTAL, DAYS_BIRTH, ...).
- "facts": our own field names (income, debt, credit_score, ...).
For "home_credit" and "facts" each row is one verified value per field, so the five disagreeing
sources are simulated around it (data_gen.report); conflicts and trust learning still work.
An optional label column (default / TARGET) is stored hidden and revealed by "Reveal outcomes".
"""
import csv
import io
import uuid
from collections import Counter

import numpy as np

from . import data_gen, engine, ledger

FACTS = ["income", "debt", "credit_score", "employment_years", "age", "loan_amount"]
LABELS = ("default", "actual_default", "target")
HOME_CREDIT = ("amt_income_total", "amt_credit", "days_birth")
UNEMPLOYED = 365243  # Home Credit's DAYS_EMPLOYED placeholder for pensioners and the unemployed
MAX_ROWS = {"model": 1000, "ai": 20}  # AI mode takes seconds per row and spends provider quota
TRUE, FALSE = {"1", "1.0", "true", "yes", "y", "t"}, {"0", "0.0", "false", "no", "n", "f"}


def num(v):
    if v is None or str(v).strip() == "":
        return None
    try:
        return float(str(v).strip().replace(",", ""))
    except ValueError:
        raise ValueError(f"'{v}' is not a number")


def flag(v):
    if v is None or str(v).strip() == "":
        return None
    s = str(v).strip().lower()
    if s in TRUE or s in FALSE:
        return s in TRUE
    raise ValueError(f"'{v}' is not true/false or 1/0")


def read_rows(filename, fh):
    """Yields (header, row-dict) lazily so a large file is never fully loaded."""
    name = (filename or "").lower()
    if name.endswith(".csv"):
        reader = csv.reader(io.TextIOWrapper(fh, encoding="utf-8-sig", errors="replace", newline=""))
    elif name.endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        try:
            wb = load_workbook(fh, read_only=True, data_only=True)
        except Exception as e:  # corrupt or not really an xlsx
            raise ValueError(f"could not open the Excel file: {e}")
        reader = wb.worksheets[0].iter_rows(values_only=True)
    else:
        raise ValueError("upload a .csv or .xlsx file (old .xls is not supported: save it as .xlsx)")
    header = next(reader, None)
    if not header or not any(header):
        raise ValueError("the file is empty or has no header row")
    keys = [str(h or "").strip().lower() for h in header]
    for values in reader:
        if values and any(v not in (None, "") for v in values):
            yield keys, dict(zip(keys, values))


def layout(keys):
    if any("." in k and k.split(".")[0] in data_gen.SOURCES for k in keys):
        return "sources"
    if all(k in keys for k in HOME_CREDIT):
        return "home_credit"
    missing = [f for f in FACTS if f not in keys]
    if missing:
        raise ValueError(f"unrecognised columns: need source.field columns, Home Credit columns, "
                         f"or {', '.join(FACTS)} (missing {', '.join(missing)})")
    return "facts"


def home_credit_facts(r):
    score = next((s for s in (num(r.get(k)) for k in ("ext_source_2", "ext_source_3", "ext_source_1"))
                  if s is not None), None)
    income, annuity = num(r.get("amt_income_total")), num(r.get("amt_annuity"))
    days_emp, birth = num(r.get("days_employed")), num(r.get("days_birth"))
    return {
        "income": None if income is None else income / 12,  # annual -> monthly
        # shortcut: this loan's annuity stands in for debt; real existing debts are in Home Credit's bureau.csv
        "debt": None if annuity is None else annuity / 12,
        "credit_score": None if score is None else round(300 + 550 * score),  # 0-1 outside score onto 300-850
        "employment_years": None if days_emp is None else 0.0 if days_emp == UNEMPLOYED else round(abs(days_emp) / 365.25, 1),
        "age": None if birth is None else int(abs(birth) / 365.25),
        "loan_amount": num(r.get("amt_credit")),
        "identity_verified": True,  # Home Credit has no KYC result; every applicant there was identified
    }


def plain_facts(r):
    out = {f: num(r.get(f)) for f in FACTS}
    out["age"] = None if out["age"] is None else int(out["age"])
    out["credit_score"] = None if out["credit_score"] is None else round(out["credit_score"])
    v = flag(r.get("identity_verified"))
    out["identity_verified"] = True if v is None else v  # column optional
    return out


def source_columns(r):
    sources = {}
    for k, v in r.items():
        src, _, field = k.partition(".")
        if src in data_gen.SOURCES and field and str(v if v is not None else "").strip() != "":
            sources.setdefault(src, {})[field] = flag(v) if field == "identity_verified" else num(v)
    return sources


def label(r):
    for k in LABELS:
        if k in r:
            return flag(r[k])
    return None


def run(filename, fh, mode="model", limit=100, rng=None, ai_decider=None):
    if mode not in MAX_ROWS:
        raise ValueError(f"mode must be one of {tuple(MAX_ROWS)}")
    limit = max(1, min(int(limit), MAX_ROWS[mode]))
    rng = rng or np.random.default_rng()
    kind, decided, skipped, labelled, by_decision, read = None, [], [], 0, Counter(), 0
    for n, (keys, r) in enumerate(read_rows(filename, fh), start=2):  # row 1 is the header
        if read >= limit:
            break
        read += 1
        kind = kind or layout(keys)
        try:
            y = label(r)
            if kind == "sources":
                sources, truth = source_columns(r), None
            else:
                truth = home_credit_facts(r) if kind == "home_credit" else plain_facts(r)
                gaps = [f for f, v in truth.items() if v is None]
                if gaps:
                    raise ValueError(f"missing {', '.join(gaps)}")
                if truth["income"] <= 0 or min(truth[f] for f in FACTS) < 0:
                    raise ValueError("income must be positive and other numbers non-negative")
                sources = data_gen.report(truth, rng)
            aid = f"import-{uuid.uuid4().hex[:10]}"
            trace = engine.decide(sources, aid, mode, ai_decider=ai_decider)
        except (ValueError, RuntimeError) as e:  # bad row, or the AI gave no valid answer: skip it, keep going
            skipped.append({"row": n, "error": str(e)})
            continue
        if y is not None:  # hidden until "Reveal outcomes", like the simulator's ground truth
            ledger.save_truth(aid, truth, y)
            labelled += 1
        decided.append(trace["id"])
        by_decision[trace["decision"]["outcome"]] += 1
    if kind is None:
        raise ValueError("the file has a header but no data rows")
    return {"layout": kind, "rows_read": read, "decided": len(decided), "with_outcome_labels": labelled,
            "by_decision": by_decision, "skipped": len(skipped), "errors": skipped[:50],
            "decision_ids": decided[:50], "row_limit": limit}
