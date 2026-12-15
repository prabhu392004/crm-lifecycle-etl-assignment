import csv
import json
import re
import sqlite3
from pathlib import Path

TEAMS = ["Inside Sales", "Enterprise Sales", "Customer Success (Onboarding)", "Service", "Renewals",
         "Win-back", "Account Management", "Marketing Nurture", "Reactivation", "Suppressed (no queue)"]
PRIO = {"High": 0, "Medium": 1, "Low": 2}

SCHEMA = """
CREATE TABLE leads_clean(lead_id TEXT PRIMARY KEY, email TEXT, first_name TEXT, last_name TEXT, phone TEXT,
  company TEXT, industry TEXT, company_size INTEGER, country TEXT, source TEXT, lead_status TEXT,
  created_date TEXT, owner TEXT, merged_ids TEXT, flags TEXT);
CREATE TABLE lead_id_map(source_lead_id TEXT PRIMARY KEY, survivor_lead_id TEXT);
CREATE TABLE activities(activity_id TEXT PRIMARY KEY, lead_id TEXT, activity_type TEXT, activity_date TEXT);
CREATE TABLE opportunities(opp_id TEXT PRIMARY KEY, lead_id TEXT, stage TEXT, is_open INTEGER, amount REAL, close_date TEXT);
CREATE TABLE orders(order_id TEXT PRIMARY KEY, lead_id TEXT, order_date TEXT, amount REAL, contract_end_date TEXT);
CREATE TABLE tickets(ticket_id TEXT PRIMARY KEY, lead_id TEXT, opened_date TEXT, status TEXT, severity TEXT);
CREATE TABLE rejects(source_file TEXT, record_id TEXT, reason TEXT, raw_json TEXT);
CREATE TABLE lead_lifecycle(lead_id TEXT PRIMARY KEY, email TEXT, name TEXT, company TEXT, country TEXT, source TEXT,
  owner TEXT, lead_status TEXT, company_size INTEGER, score REAL, last_activity_date TEXT, is_customer INTEGER,
  ltv REAL, first_order_date TEXT, latest_contract_end TEXT, days_to_contract_end INTEGER,
  open_high_ticket INTEGER, stage TEXT, team TEXT, priority TEXT, reason TEXT, rules_version TEXT, as_of TEXT);
"""
SNAP = """CREATE TABLE IF NOT EXISTS lead_stage_snapshot(snapshot_date TEXT, lead_id TEXT, stage TEXT, team TEXT,
  priority TEXT, score REAL, rules_version TEXT, PRIMARY KEY(snapshot_date, lead_id));
CREATE TABLE IF NOT EXISTS run_log(as_of TEXT PRIMARY KEY, rules_version TEXT, stats_json TEXT);"""
TABLES = ["leads_clean", "lead_id_map", "activities", "opportunities", "orders", "tickets",
          "rejects", "lead_lifecycle"]


def _s(v): return v.isoformat() if hasattr(v, "isoformat") else v


def _ins(con, table, cols, rows):
    con.executemany(f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                    [[_s(r[c]) for c in cols] for r in rows])


def load_warehouse(db_path, d, cfg, as_of, stats):
    """Idempotent: current-state tables are rebuilt in one transaction; the snapshot and
    run_log rows for this as_of date are replaced, earlier dates are kept."""
    con = sqlite3.connect(db_path)
    try:
        con.executescript(SNAP)
        with con:
            for t in TABLES: con.execute(f"DROP TABLE IF EXISTS {t}")
            con.executescript(SCHEMA)
            leads = [dict(l, merged_ids=",".join(l["merged_ids"]), flags=",".join(l["flags"])) for l in d["leads"]]
            _ins(con, "leads_clean", ["lead_id", "email", "first_name", "last_name", "phone", "company", "industry",
                 "company_size", "country", "source", "lead_status", "created_date", "owner", "merged_ids", "flags"], leads)
            con.executemany("INSERT INTO lead_id_map VALUES(?,?)", sorted(d["id_map"].items()))
            _ins(con, "activities", ["activity_id", "lead_id", "activity_type", "activity_date"], d["activities"])
            _ins(con, "opportunities", ["opp_id", "lead_id", "stage", "is_open", "amount", "close_date"], d["opportunities"])
            _ins(con, "orders", ["order_id", "lead_id", "order_date", "amount", "contract_end_date"], d["orders"])
            _ins(con, "tickets", ["ticket_id", "lead_id", "opened_date", "status", "severity"], d["tickets"])
            con.executemany("INSERT INTO rejects VALUES(?,?,?,?)",
                            [(f, i, r, json.dumps(raw, ensure_ascii=False)) for f, i, r, raw in d["rejects"]])
            cols = ["lead_id", "email", "name", "company", "country", "source", "owner", "lead_status", "company_size",
                    "score", "last_activity_date", "is_customer", "ltv", "first_order_date", "latest_contract_end",
                    "days_to_contract_end", "open_high_ticket", "stage", "team", "priority", "reason",
                    "rules_version", "as_of"]
            _ins(con, "lead_lifecycle", cols, d["lifecycle"])
            con.execute("DELETE FROM lead_stage_snapshot WHERE snapshot_date=?", (as_of.isoformat(),))
            con.execute("""INSERT INTO lead_stage_snapshot SELECT as_of, lead_id, stage, team, priority, score,
                           rules_version FROM lead_lifecycle""")
            con.execute("DELETE FROM run_log WHERE as_of=?", (as_of.isoformat(),))
            con.execute("INSERT INTO run_log VALUES(?,?,?)",
                        (as_of.isoformat(), cfg["rules_version"], json.dumps(stats)))
    finally:
        con.close()


def write_queues(out_dir, lifecycle):
    qdir = Path(out_dir) / "queues"
    qdir.mkdir(parents=True, exist_ok=True)
    cols = ["priority", "lead_id", "name", "email", "company", "country", "source", "owner", "stage", "score",
            "ltv", "days_to_contract_end", "reason"]
    counts = {}
    for team in TEAMS:
        rows = sorted((r for r in lifecycle if r["team"] == team),
                      key=lambda r: (PRIO[r["priority"]], -(r["ltv"] or 0), -(r["score"] or 0), r["lead_id"]))
        slug = re.sub(r"[^a-z0-9]+", "_", team.lower()).strip("_")
        with open(qdir / f"{slug}.csv", "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh); w.writerow(cols)
            for r in rows: w.writerow([r[c] if r[c] is not None else "" for c in cols])
        counts[team] = len(rows)
    return counts


def write_rejects(out_dir, rejects):
    p = Path(out_dir) / "rejects.csv"
    with open(p, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow(["source_file", "record_id", "reason", "raw_record"])
        for f, i, r, raw in sorted(rejects, key=lambda x: (x[0], x[2], x[1])):
            w.writerow([f, i, r, json.dumps(raw, ensure_ascii=False)])
