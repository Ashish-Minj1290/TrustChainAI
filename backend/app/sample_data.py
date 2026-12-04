"""Write a test file in the Kaggle Home Credit application_train column format.

    python -m app.sample_data [rows] [path]      (default: 500 rows, ../datasets/home_credit_sample.xlsx)

The rows are SYNTHETIC: Kaggle's rules forbid redistributing the real data, and downloading it needs a
Kaggle login. Values come from the same hidden "reality" as the simulator, converted to Home Credit's
units (annual amounts, negative day counts, 0-1 outside scores), so TARGET is learnable and the file
goes through exactly the import path the real application_train.csv would.
"""
import os
import sys

import numpy as np
from openpyxl import Workbook

from .data_gen import default_prob, true_applicant
from .importer import UNEMPLOYED

COLUMNS = ["SK_ID_CURR", "TARGET", "NAME_CONTRACT_TYPE", "AMT_INCOME_TOTAL", "AMT_CREDIT", "AMT_ANNUITY",
           "DAYS_BIRTH", "DAYS_EMPLOYED", "EXT_SOURCE_1", "EXT_SOURCE_2", "EXT_SOURCE_3"]
NOTES = [
    "Synthetic test data in the Kaggle 'Home Credit Default Risk' application_train column format.",
    "It is NOT the real Home Credit data. Get that from kaggle.com/competitions/home-credit-default-risk "
    "(login and accepting the competition rules required), then upload application_train.csv directly.",
    "Units follow Home Credit: AMT_* are annual amounts, DAYS_* are negative days before the application, "
    f"DAYS_EMPLOYED = {UNEMPLOYED} means not employed, EXT_SOURCE_* are 0-1 outside credit scores (some blank).",
    "TARGET: 1 = the loan defaulted, 0 = repaid. TrustChain hides it until you click Reveal outcomes.",
]


def row(i, rng):
    t = true_applicant(rng)
    s = (t["credit_score"] - 300) / 550
    noisy = lambda: None if rng.random() < 0.3 else round(float(np.clip(s + rng.normal(0, 0.08), 0, 1)), 6)
    return [100000 + i, int(rng.random() < default_prob(t)), "Cash loans",
            round(t["income"] * 12, 1), t["loan_amount"], round(t["debt"] * 12, 1),
            -int(t["age"] * 365.25 + rng.integers(0, 365)),
            UNEMPLOYED if t["employment_years"] == 0 else -int(round(t["employment_years"] * 365.25)),
            noisy(), round(s, 6), noisy()]


def write(path, n=500, seed=11):
    rng = np.random.default_rng(seed)
    wb = Workbook()
    ws = wb.active
    ws.title = "application_train"
    ws.append(COLUMNS)
    for i in range(n):
        ws.append(row(i, rng))
    ws.freeze_panes = "A2"
    readme = wb.create_sheet("README")
    for line in NOTES:
        readme.append([line])
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 500
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "..", "..", "datasets", "home_credit_sample.xlsx")
    print(os.path.abspath(write(out, n)))
