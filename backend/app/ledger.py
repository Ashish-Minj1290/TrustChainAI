"""Append-only, hash-chained audit ledger on SQLite.

Every decision trace and every outcome is one ledger entry. Each entry's hash covers
the previous hash, so editing any past row breaks verify() from that row onward.
"""
import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone

GENESIS = "0" * 64
DEFAULT_TRUST = (4.0, 1.0)  # Beta prior: 0.8 trust, weak, so evidence moves it quickly

SCHEMA = """
CREATE TABLE IF NOT EXISTS ledger (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL, ref_id TEXT NOT NULL, payload TEXT NOT NULL,
  prev_hash TEXT NOT NULL, hash TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ledger_ref ON ledger(kind, ref_id);
-- hidden ground truth, used only by the outcome simulator
CREATE TABLE IF NOT EXISTS truth (applicant_id TEXT PRIMARY KEY, truth_json TEXT NOT NULL, actual_default INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS source_trust (key TEXT PRIMARY KEY, alpha REAL NOT NULL, beta REAL NOT NULL);
CREATE TABLE IF NOT EXISTS trust_history (id INTEGER PRIMARY KEY AUTOINCREMENT, resolved INTEGER, key TEXT, trust REAL);
"""


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def db_path():
    return os.environ.get("TRUSTCHAIN_DB") or os.path.join(os.path.dirname(__file__), "..", "data", "trustchain.db")


def db():
    path = db_path()
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    c = sqlite3.connect(path, isolation_level=None)  # autocommit; we open transactions explicitly
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def canonical(payload):
    return json.dumps(payload, sort_keys=True, separators=(",", ":"))


def entry_hash(prev_hash, kind, ref_id, payload_json, created_at):
    return hashlib.sha256(f"{prev_hash}|{kind}|{ref_id}|{created_at}|{payload_json}".encode()).hexdigest()


def append(kind, ref_id, payload):
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")  # serialise writers so two entries can't share a prev_hash
        row = c.execute("SELECT hash FROM ledger ORDER BY seq DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else GENESIS
        body, ts = canonical(payload), now()
        h = entry_hash(prev, kind, ref_id, body, ts)
        c.execute("INSERT INTO ledger (kind, ref_id, payload, prev_hash, hash, created_at) VALUES (?,?,?,?,?,?)",
                  (kind, ref_id, body, prev, h, ts))
        c.execute("COMMIT")
        return h
    except Exception:
        c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def verify():
    c = db()
    prev, n = GENESIS, 0
    for r in c.execute("SELECT * FROM ledger ORDER BY seq"):
        n += 1
        expected = entry_hash(prev, r["kind"], r["ref_id"], r["payload"], r["created_at"])
        if r["prev_hash"] != prev or r["hash"] != expected:
            c.close()
            return {"valid": False, "entries": n, "broken_at_seq": r["seq"], "ref_id": r["ref_id"], "kind": r["kind"]}
        prev = r["hash"]
    c.close()
    return {"valid": True, "entries": n, "head": prev}


def get(kind, ref_id):
    c = db()
    r = c.execute("SELECT payload, hash, created_at FROM ledger WHERE kind=? AND ref_id=? ORDER BY seq DESC LIMIT 1",
                  (kind, ref_id)).fetchone()
    c.close()
    return ({**json.loads(r["payload"]), "_hash": r["hash"], "_recorded_at": r["created_at"]}) if r else None


def all_of(kind):
    c = db()
    rows = [json.loads(r["payload"]) for r in c.execute("SELECT payload FROM ledger WHERE kind=? ORDER BY seq", (kind,))]
    c.close()
    return rows


def pending_decision_ids():
    c = db()
    ids = [r[0] for r in c.execute(
        "SELECT d.ref_id FROM ledger d WHERE d.kind='decision' AND NOT EXISTS "
        "(SELECT 1 FROM ledger o WHERE o.kind='outcome' AND o.ref_id=d.ref_id) ORDER BY d.seq")]
    c.close()
    return ids


# ---- hidden truth (simulation only) ----
def save_truth(applicant_id, truth, actual_default):
    c = db()
    c.execute("INSERT OR REPLACE INTO truth VALUES (?,?,?)", (applicant_id, json.dumps(truth), int(actual_default)))
    c.close()


def get_truth(applicant_id):
    c = db()
    r = c.execute("SELECT * FROM truth WHERE applicant_id=?", (applicant_id,)).fetchone()
    c.close()
    return (json.loads(r["truth_json"]), bool(r["actual_default"])) if r else (None, None)


# ---- source trust: Beta(alpha, beta) per "source.field" ----
def get_trust():
    c = db()
    out = {r["key"]: (r["alpha"], r["beta"]) for r in c.execute("SELECT * FROM source_trust")}
    c.close()
    return out


def trust_value(trust, key):
    a, b = trust.get(key, DEFAULT_TRUST)
    return a / (a + b)


def bump_trust(key, good):
    c = db()
    a, b = DEFAULT_TRUST
    r = c.execute("SELECT alpha, beta FROM source_trust WHERE key=?", (key,)).fetchone()
    if r:
        a, b = r["alpha"], r["beta"]
    a, b = (a + 1, b) if good else (a, b + 1)
    c.execute("INSERT OR REPLACE INTO source_trust VALUES (?,?,?)", (key, a, b))
    c.close()


def snapshot_trust(resolved):
    trust = get_trust()
    c = db()
    c.executemany("INSERT INTO trust_history (resolved, key, trust) VALUES (?,?,?)",
                  [(resolved, k, trust_value(trust, k)) for k in trust])
    c.close()


def trust_history():
    c = db()
    rows = [dict(r) for r in c.execute("SELECT resolved, key, trust FROM trust_history ORDER BY id")]
    c.close()
    return rows


def tamper_one():
    """Demo only: silently flip the decision inside the first decision entry."""
    c = db()
    r = c.execute("SELECT seq, payload FROM ledger WHERE kind='decision' ORDER BY seq LIMIT 1").fetchone()
    if not r:
        c.close()
        return None
    p = json.loads(r["payload"])
    p["decision"]["outcome"] = "REJECT" if p["decision"]["outcome"] == "APPROVE" else "APPROVE"
    c.execute("UPDATE ledger SET payload=? WHERE seq=?", (canonical(p), r["seq"]))
    c.close()
    return r["seq"]


def reset():
    c = db()
    c.executescript("DROP TABLE ledger; DROP TABLE truth; DROP TABLE source_trust; DROP TABLE trust_history;")
    c.close()
