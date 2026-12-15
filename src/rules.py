"""Lifecycle classification. Pure function: facts + config + as_of -> (stage, team, priority, reason).
Rules are evaluated top to bottom; the first match wins (precedence)."""

SUPPRESSED = "Suppressed (no queue)"


def _money(v): return f"${v:,.0f}"


def classify(f, cfg, as_of):
    c, t, o = cfg["customer"], cfg["thresholds"], cfg["opportunity"]
    big_size = (f.get("company_size") or 0) >= o["enterprise_company_size"]

    if f["is_customer"]:
        end = f["latest_contract_end"]
        days_to_end = (end - as_of).days
        # 1. Unresolved service problem beats every commercial motion
        if f["service_trigger"]:
            return ("Customer - At Risk", "Service", "High",
                    f"{f['service_trigger']}; hold sales and renewal outreach until resolved "
                    f"(LTV {_money(f['ltv'])}, contract ends in {days_to_end} days)")
        # 2. Renewal window, including recently lapsed (grace period)
        if -c["overdue_grace_days"] <= days_to_end <= c["renewal_window_days"]:
            pr = "High" if days_to_end <= c["renewal_high_priority_days"] else "Medium"
            when = (f"ends in {days_to_end} days" if days_to_end >= 0
                    else f"ended {-days_to_end} days ago (within {c['overdue_grace_days']}-day grace)")
            return ("Customer - Renewal Window", "Renewals", pr, f"Contract {when}; LTV {_money(f['ltv'])}")
        # 3. Lapsed beyond grace
        if days_to_end < -c["overdue_grace_days"]:
            pr = "Medium" if f["ltv"] >= c["high_value_ltv"] else "Low"
            return ("Customer - Lapsed", "Win-back", pr,
                    f"Contract ended {-days_to_end} days ago with no later contract; LTV {_money(f['ltv'])}")
        # 4. Onboarding
        since = (as_of - f["first_order_date"]).days
        if since <= c["onboarding_days"]:
            pr = "High" if since <= c["onboarding_high_priority_days"] else "Medium"
            return ("Customer - Onboarding", "Customer Success (Onboarding)", pr,
                    f"First order {since} days ago (onboarding window {c['onboarding_days']} days)")
        # 5. Active
        pr = "Medium" if f["ltv"] >= c["high_value_ltv"] else "Low"
        return ("Customer - Active", "Account Management", pr,
                f"Active contract ending in {days_to_end} days; LTV {_money(f['ltv'])}")

    # ---- non-customers ----
    if f["lead_status"] == "disqualified":
        return ("Disqualified", SUPPRESSED, "Low", "Marked Disqualified by sales; never routed to a sales queue")

    if f["open_opp"]:
        stage, amt = f["open_opp"]["stage"], f["open_opp"]["amount"]
        ent = (amt or 0) >= o["enterprise_amount"] or big_size
        why = (f"amount {_money(amt)} >= {_money(o['enterprise_amount'])}" if (amt or 0) >= o["enterprise_amount"]
               else f"company size {f['company_size']} >= {o['enterprise_company_size']}") if ent else "below enterprise thresholds"
        pr = "High" if stage == "Negotiation" or (amt or 0) >= o["enterprise_amount"] else ("Medium" if stage == "Proposal" else "Low")
        return ("Opportunity", "Enterprise Sales" if ent else "Inside Sales", pr,
                f"Open {stage} opportunity ({_money(amt) if amt else 'amount unknown'}); {why}")

    last_touch = max([d for d in (f["last_activity"], f["created_date"]) if d])
    idle = (as_of - last_touch).days
    if f["lead_status"] == "lost" or f["closed_lost_no_followup"]:
        reengaged = f["score"] >= t["sql"] or (f["last_activity"] and
                                               (as_of - f["last_activity"]).days <= cfg["reengage_days"])
        why = "marked Lost" if f["lead_status"] == "lost" else "last opportunity Closed Lost with no activity since"
        return ("Lost", "Reactivation", "Medium" if reengaged else "Low",
                f"Lead {why}; " + ("recent engagement detected (score %.0f)" % f["score"] if reengaged
                                    else f"idle {idle} days"))
    if f["score"] >= t["sql"]:
        team = "Enterprise Sales" if big_size else "Inside Sales"
        return ("SQL", team, "High" if f["score"] >= 80 else "Medium",
                f"Score {f['score']} >= SQL threshold {t['sql']}"
                + (f"; company size {f['company_size']} routes to Enterprise" if big_size else ""))
    if f["score"] >= t["mql"]:
        return ("MQL", "Marketing Nurture", "Medium", f"Score {f['score']} between MQL {t['mql']} and SQL {t['sql']}")
    if idle <= cfg["dormant_days"]:
        return ("Subscriber", "Marketing Nurture", "Low", f"Low engagement (score {f['score']}); last touch {idle} days ago")
    return ("Dormant", "Reactivation", "Low", f"No activity or creation in {idle} days (> {cfg['dormant_days']})")
