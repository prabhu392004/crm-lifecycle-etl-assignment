"""Field-level cleaning and per-table validation. Nothing is dropped silently:
every rejected row is returned with a reason code."""
import math
import re
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
COUNTRY = {"united kingdom": "GB", "uk": "GB", "gb": "GB",
           "usa": "US", "us": "US", "united states": "US",
           "india": "IN", "in": "IN", "germany": "DE", "de": "DE",
           "uae": "AE", "united arab emirates": "AE"}
LEAD_STATUSES = {"new", "working", "qualified", "converted", "lost", "disqualified"}
ACTIVITY_TYPES = {"web_visit", "email_open", "form_submit", "call", "meeting", "demo_request"}
OPEN_STAGES = {"qualification", "proposal", "negotiation"}
CLOSED_STAGES = {"closed won", "closed lost"}
TICKET_STATUSES = {"open", "pending", "escalated", "closed"}
SEVERITIES = {"low", "medium", "high"}


def parse_date(raw):
    """Strict parse of YYYY-MM-DD, DD/MM/YYYY (day first), DD-Mon-YYYY. None if invalid."""
    s = (raw or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    parts = None
    if m:
        parts = (int(m[1]), int(m[2]), int(m[3]))
    else:
        m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
        if m:
            parts = (int(m[3]), int(m[2]), int(m[1]))
        else:
            m = re.fullmatch(r"(\d{1,2})-([A-Za-z]{3})-(\d{4})", s)
            if m and m[2].lower() in MONTHS:
                parts = (int(m[3]), MONTHS[m[2].lower()], int(m[1]))
    if not parts:
        return None
    try:
        return date(*parts)
    except ValueError:
        return None


def parse_amount(raw):
    s = (raw or "").strip().replace("$", "").replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    return v if math.isfinite(v) and v > 0 else None


def clean_email(raw):
    e = (raw or "").strip().lower()
    return e, (bool(e) and bool(EMAIL_RE.match(e)))


def clean_phone(raw):
    s = (raw or "").strip()
    digits = re.sub(r"\D", "", s)
    if s.startswith("+") and len(digits) >= 11:
        return "+" + digits
    if len(digits) == 10 and len(set(digits)) > 1:
        return digits
    return None  # blank, '12345', too short


def clean_country(raw):
    return COUNTRY.get((raw or "").strip().lower())


def clean_leads(rows, protected_ids=frozenset()):
    """protected_ids: raw lead_ids that own orders/open opps - kept even with a bad email."""
    clean, rejects, seen = [], [], set()
    for r in rows:
        lid = r["lead_id"].strip()
        if lid in seen:
            rejects.append((lid, "duplicate_lead_id", r)); continue
        seen.add(lid)
        email, ok = clean_email(r["email"])
        if not ok and lid not in protected_ids:
            rejects.append((lid, "missing_email" if not email else "invalid_email", r)); continue
        created = parse_date(r["created_date"])
        if created is None:
            rejects.append((lid, "bad_created_date", r)); continue
        status = r["lead_status"].strip().lower()
        phone, country = clean_phone(r["phone"]), clean_country(r["country"])
        size = r["company_size"].strip()
        flags = []
        if not ok: flags.append("no_valid_email_kept_for_customer")
        if phone is None: flags.append("phone_incomplete")
        if country is None: flags.append("country_unmapped")
        if status not in LEAD_STATUSES: flags.append("status_unmapped")
        clean.append({
            "lead_id": lid, "email": email if ok else None,
            "first_name": r["first_name"].strip().title(), "last_name": r["last_name"].strip().title(),
            "phone": phone, "company": r["company"].strip(), "industry": r["industry"].strip() or None,
            "company_size": int(size) if size.isdigit() else None,
            "country": country or "UNKNOWN", "source": r["source"].strip() or "Unknown",
            "lead_status": status if status in LEAD_STATUSES else "unknown",
            "created_date": created, "owner": r["owner"].strip() or None, "flags": flags})
    return clean, rejects


def _check_parent(lid, valid_ids, rejected_ids, kind):
    if lid in valid_ids: return None
    return f"parent_lead_rejected" if lid in rejected_ids else f"orphan_{kind}"


def clean_activities(rows, valid_ids, rejected_ids, as_of):
    clean, rejects, seen, merged = [], [], {}, 0
    for r in rows:
        aid, lid = r["activity_id"].strip(), r["lead_id"].strip()
        typ, d = r["activity_type"].strip().lower(), parse_date(r["activity_date"])
        key = (lid, typ, d)
        if aid in seen:
            if seen[aid] == key: merged += 1
            else: rejects.append((aid, "conflicting_duplicate_id", r))
            continue
        seen[aid] = key
        reason = (("bad_date" if d is None else None) or
                  ("unknown_activity_type" if typ not in ACTIVITY_TYPES else None) or
                  ("future_dated" if d > as_of else None) or
                  _check_parent(lid, valid_ids, rejected_ids, "activity"))
        if reason: rejects.append((aid, reason, r)); continue
        clean.append({"activity_id": aid, "lead_id": lid, "activity_type": typ, "activity_date": d})
    return clean, rejects, merged


def clean_opportunities(rows, valid_ids, rejected_ids):
    clean, rejects, seen = [], [], set()
    for r in rows:
        oid, lid = r["opp_id"].strip(), r["lead_id"].strip()
        if oid in seen: rejects.append((oid, "duplicate_id", r)); continue
        seen.add(oid)
        stage, close, amt = r["stage"].strip().lower(), parse_date(r["close_date"]), parse_amount(r["amount"])
        reason = (("bad_date" if close is None else None) or
                  ("unknown_stage" if stage not in OPEN_STAGES | CLOSED_STAGES else None) or
                  _check_parent(lid, valid_ids, rejected_ids, "opportunity"))
        if reason: rejects.append((oid, reason, r)); continue
        clean.append({"opp_id": oid, "lead_id": lid, "stage": stage.title(), "is_open": stage in OPEN_STAGES,
                      "amount": amt, "close_date": close,
                      "flags": [] if amt else ["amount_missing_or_invalid"]})
    return clean, rejects


def clean_orders(rows, valid_ids, rejected_ids):
    clean, rejects, seen = [], [], set()
    for r in rows:
        oid, lid = r["order_id"].strip(), r["lead_id"].strip()
        if oid in seen: rejects.append((oid, "duplicate_id", r)); continue
        seen.add(oid)
        od, ce, amt = parse_date(r["order_date"]), parse_date(r["contract_end_date"]), parse_amount(r["amount"])
        reason = (("bad_date" if od is None or ce is None else None) or
                  ("contract_end_before_order" if ce <= od else None) or
                  ("bad_amount" if amt is None else None) or
                  _check_parent(lid, valid_ids, rejected_ids, "order"))
        if reason: rejects.append((oid, reason, r)); continue
        clean.append({"order_id": oid, "lead_id": lid, "order_date": od, "amount": amt, "contract_end_date": ce})
    return clean, rejects


def clean_tickets(rows, valid_ids, rejected_ids):
    clean, rejects, seen = [], [], set()
    for r in rows:
        tid, lid = r["ticket_id"].strip(), r["lead_id"].strip()
        if tid in seen: rejects.append((tid, "duplicate_id", r)); continue
        seen.add(tid)
        opened, st, sev = parse_date(r["opened_date"]), r["status"].strip().lower(), r["severity"].strip().lower()
        reason = (("bad_date" if opened is None else None) or
                  ("unknown_status" if st not in TICKET_STATUSES else None) or
                  ("unknown_severity" if sev not in SEVERITIES else None) or
                  _check_parent(lid, valid_ids, rejected_ids, "ticket"))
        if reason: rejects.append((tid, reason, r)); continue
        clean.append({"ticket_id": tid, "lead_id": lid, "opened_date": opened,
                      "status": st, "severity": sev})
    return clean, rejects
