import sqlite3
from datetime import date
from src.run import run

T = date(2026, 11, 16)


def q(db, sql): 
    c = sqlite3.connect(db); r = c.execute(sql).fetchall(); c.close(); return r


def test_idempotent_and_reconciled(tmp_path):
    out, db = str(tmp_path), str(tmp_path / "w.db")
    s1 = run(T, out_dir=out, db_path=db)
    counts1 = {t: q(db, f"select count(*) from {t}")[0][0] for t in
               ["leads_clean", "activities", "orders", "tickets", "rejects", "lead_lifecycle", "lead_stage_snapshot"]}
    s2 = run(T, out_dir=out, db_path=db)                      # re-run: no duplicates
    counts2 = {t: q(db, f"select count(*) from {t}")[0][0] for t in counts1}
    assert counts1 == counts2 and s1 == s2
    assert q(db, "select count(*) from run_log")[0][0] == 1
    assert counts1["lead_lifecycle"] == 240 and counts1["rejects"] == 27


def test_every_clean_lead_has_one_stage_one_team_and_reason(tmp_path):
    db = str(tmp_path / "w.db"); run(T, out_dir=str(tmp_path), db_path=db)
    assert q(db, "select count(*) from lead_lifecycle where stage is null or team is null or reason is null")[0][0] == 0
    assert q(db, "select count(*) - count(distinct lead_id) from lead_lifecycle")[0][0] == 0


def test_duplicate_children_attach_to_survivor(tmp_path):
    db = str(tmp_path / "w.db"); run(T, out_dir=str(tmp_path), db_path=db)
    assert q(db, "select survivor_lead_id from lead_id_map where source_lead_id='L9006'") == [("L0133",)]
    assert q(db, "select count(*) from activities where lead_id='L9006'")[0][0] == 0
    assert q(db, "select count(*) from activities where lead_id='L0133' and activity_date>='2026-11-13'")[0][0] >= 2


def test_future_dated_demo_requests_do_not_score(tmp_path):
    db = str(tmp_path / "w.db"); run(T, out_dir=str(tmp_path), db_path=db)
    assert q(db, "select count(*) from activities where activity_date > '2026-11-16'")[0][0] == 0
    assert q(db, "select count(*) from rejects where reason='future_dated'")[0][0] == 4


def test_snapshots_keep_history_across_dates(tmp_path):
    db = str(tmp_path / "w.db")
    run(date(2026, 11, 15), out_dir=str(tmp_path), db_path=db); run(T, out_dir=str(tmp_path), db_path=db)
    assert q(db, "select count(distinct snapshot_date) from lead_stage_snapshot")[0][0] == 2
