"""CRM lifecycle ETL.  Usage: python -m src.run --as-of 2026-11-16"""
import argparse
import csv
import json
import logging
from datetime import date
from pathlib import Path

from .clean import (clean_activities, clean_leads, clean_opportunities, clean_orders,
                    clean_tickets, parse_date, OPEN_STAGES)
from .config import load_config
from .dedupe import dedupe_leads, remap
from .load import load_warehouse, write_queues, write_rejects
from .rules import classify
from .score import lead_score

log = logging.getLogger("etl")


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def build_facts(lead, acts, opps, orders, tickets, cfg, as_of):
    score = lead_score([(a["activity_type"], a["activity_date"]) for a in acts], cfg, as_of)
    open_set = set(cfg["open_ticket_statuses"])
    trig = None
    for t in sorted(tickets, key=lambda t: t["opened_date"]):
        if t["status"] not in open_set: continue
        if t["status"] == "escalated":
            trig = f"Escalated {t['severity']}-severity ticket {t['ticket_id']}"; break
        if t["severity"] == "high" and not trig:
            trig = f"Open High-severity ticket {t['ticket_id']} ({t['status']})"
    open_opps = [o for o in opps if o["is_open"]]
    best = max(open_opps, key=lambda o: o["amount"] or 0) if open_opps else None
    last_act = max((a["activity_date"] for a in acts), default=None)
    lost = [o for o in opps if o["stage"] == "Closed Lost"]
    lost_nf = bool(lost) and not open_opps and not any(o["stage"] == "Closed Won" for o in opps) and \
        not (last_act and last_act > max(o["close_date"] for o in lost))
    f = {"is_customer": bool(orders), "lead_status": lead["lead_status"], "score": score,
         "last_activity": last_act, "created_date": lead["created_date"], "company_size": lead["company_size"],
         "open_opp": {"stage": best["stage"], "amount": best["amount"]} if best else None,
         "closed_lost_no_followup": lost_nf, "service_trigger": trig,
         "ltv": sum(o["amount"] for o in orders)}
    if orders:
        f["latest_contract_end"] = max(o["contract_end_date"] for o in orders)
        f["first_order_date"] = min(o["order_date"] for o in orders)
    return f


def run(as_of, raw_dir="data/raw", out_dir="output", db_path="output/warehouse.db", config_path="config/rules.json"):
    cfg = load_config(config_path)
    raw = {n: read_csv(Path(raw_dir) / f"{n}.csv") for n in ["leads", "activities", "opportunities", "orders", "tickets"]}
    stats = {n: {"input": len(r)} for n, r in raw.items()}
    for n, r in raw.items(): log.info("EXTRACT %-13s rows=%d", n, len(r))

    protected = {r["lead_id"].strip() for r in raw["orders"]} | \
                {r["lead_id"].strip() for r in raw["opportunities"] if r["stage"].strip().lower() in OPEN_STAGES}
    leads, rej_leads = clean_leads(raw["leads"], protected)
    rejected_ids = {i for i, _, _ in rej_leads}
    survivors, id_map = dedupe_leads(leads)
    valid = set(id_map)
    stats["leads"].update(rejected=len(rej_leads), survivors=len(survivors), merged_duplicates=len(leads) - len(survivors))
    log.info("CLEAN   leads         in=%d rejected=%d merged_dupes=%d survivors=%d",
             len(raw["leads"]), len(rej_leads), len(leads) - len(survivors), len(survivors))

    acts, rej_a, merged_a = clean_activities(raw["activities"], valid, rejected_ids, as_of)
    opps, rej_o = clean_opportunities(raw["opportunities"], valid, rejected_ids)
    orders, rej_r = clean_orders(raw["orders"], valid, rejected_ids)
    tix, rej_t = clean_tickets(raw["tickets"], valid, rejected_ids)
    for name, clean, rej, extra in [("activities", acts, rej_a, merged_a), ("opportunities", opps, rej_o, 0),
                                    ("orders", orders, rej_r, 0), ("tickets", tix, rej_t, 0)]:
        stats[name].update(clean=len(clean), rejected=len(rej), merged_duplicates=extra)
        log.info("CLEAN   %-13s in=%d clean=%d rejected=%d merged_dupes=%d", name, stats[name]["input"], len(clean), len(rej), extra)
    for rows in (acts, opps, orders, tix): remap(rows, id_map)   # attach children to survivors

    by = {k: {} for k in ("a", "o", "r", "t")}
    for key, rows in zip("aorT".lower(), (acts, opps, orders, tix)):
        for r in rows: by[key].setdefault(r["lead_id"], []).append(r)

    lifecycle = []
    for l in sorted(survivors, key=lambda x: x["lead_id"]):
        lid = l["lead_id"]
        a, o, r, t = (by[k].get(lid, []) for k in "aort")
        f = build_facts(l, a, o, r, t, cfg, as_of)
        stage, team, prio, reason = classify(f, cfg, as_of)
        end = f.get("latest_contract_end")
        lifecycle.append({
            "lead_id": lid, "email": l["email"], "name": f"{l['first_name']} {l['last_name']}".strip(),
            "company": l["company"], "country": l["country"], "source": l["source"], "owner": l["owner"],
            "lead_status": l["lead_status"], "company_size": l["company_size"], "score": f["score"],
            "last_activity_date": f["last_activity"], "is_customer": int(f["is_customer"]),
            "ltv": f["ltv"] if f["is_customer"] else None, "first_order_date": f.get("first_order_date"),
            "latest_contract_end": end, "days_to_contract_end": (end - as_of).days if end else None,
            "open_high_ticket": int(bool(f["service_trigger"])), "stage": stage, "team": team,
            "priority": prio, "reason": reason, "rules_version": cfg["rules_version"], "as_of": as_of.isoformat()})
    rejects = ([("leads.csv", i, rs, raw_) for i, rs, raw_ in rej_leads] + [("activities.csv", i, rs, raw_) for i, rs, raw_ in rej_a] +
               [("opportunities.csv", i, rs, raw_) for i, rs, raw_ in rej_o] + [("orders.csv", i, rs, raw_) for i, rs, raw_ in rej_r] +
               [("tickets.csv", i, rs, raw_) for i, rs, raw_ in rej_t])

    # reconciliation: nothing may vanish
    for n, s in stats.items():
        accounted = s["rejected"] + (s["survivors"] if n == "leads" else s["clean"]) + s["merged_duplicates"]
        assert accounted == s["input"], f"{n}: {accounted} != {s['input']}"
    stats["routed_leads"] = len(lifecycle)

    Path(out_dir).mkdir(parents=True, exist_ok=True)
    data = {"leads": survivors, "id_map": id_map, "activities": acts, "opportunities": opps, "orders": orders,
            "tickets": tix, "rejects": rejects, "lifecycle": lifecycle}
    load_warehouse(db_path, data, cfg, as_of, stats)
    stats["queue_counts"] = write_queues(out_dir, lifecycle)
    write_rejects(out_dir, rejects)
    log.info("LOAD    warehouse=%s routed=%d rejects=%d", db_path, len(lifecycle), len(rejects))
    log.info("QUEUES  %s", json.dumps(stats["queue_counts"]))
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--as-of", required=True, help="YYYY-MM-DD, used as 'today'")
    ap.add_argument("--raw", default="data/raw"); ap.add_argument("--out", default="output")
    ap.add_argument("--db", default=None); ap.add_argument("--config", default="config/rules.json")
    a = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run(date.fromisoformat(a.as_of), a.raw, a.out, a.db or f"{a.out}/warehouse.db", a.config)
