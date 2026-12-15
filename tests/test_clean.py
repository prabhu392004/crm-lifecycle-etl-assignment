from datetime import date
from src.clean import (parse_date, parse_amount, clean_email, clean_phone, clean_country,
                       clean_leads, clean_activities, clean_orders)

AS_OF = date(2026, 11, 16)


def test_parse_date_formats_day_first():
    assert parse_date("2026-11-16") == date(2026, 11, 16)
    assert parse_date("05/10/2026") == date(2026, 10, 5)      # DD/MM, never MM/DD
    assert parse_date("11/08/2026") == date(2026, 8, 11)
    assert parse_date("06-Oct-2026") == date(2026, 10, 6)
    assert parse_date("31/02/2026") is None and parse_date("garbage") is None and parse_date("") is None


def test_parse_amount():
    assert parse_amount("$120,000") == 120000 and parse_amount("5000") == 5000
    assert parse_amount("") is None and parse_amount("-5") is None and parse_amount("abc") is None


def test_email_phone_country():
    assert clean_email("  HANA.PATEL@BRIGHT-WORKS-57.EXAMPLE.COM ") == ("hana.patel@bright-works-57.example.com", True)
    for bad in ("john.doe@@mail.com", "no-at-sign.com", "a@b", "x y@z.com", ""):
        assert clean_email(bad)[1] is False
    assert clean_phone("12345") is None and clean_phone("") is None
    assert clean_phone("+91 9812232974") == "+919812232974"
    assert clean_country("india") == "IN" and clean_country("UK") == "GB" and clean_country("Narnia") is None


def lead(**kw):
    base = {"lead_id": "L1", "first_name": "a", "last_name": "b", "email": "a@b.com", "phone": "", "company": "c",
            "company_size": "", "industry": "", "country": "US", "source": "Website", "lead_status": "NEW",
            "created_date": "2026-01-01", "owner": ""}
    return {**base, **kw}


def test_leads_quarantine_with_reason_and_protection():
    clean, rej = clean_leads([lead(), lead(lead_id="L2", email=""), lead(lead_id="L3", email="x@@y.com"),
                              lead(lead_id="L4", email=""), lead(lead_id="L1")], protected_ids={"L4"})
    assert [c["lead_id"] for c in clean] == ["L1", "L4"]            # L4 kept: it owns an order
    assert {(i, r) for i, r, _ in rej} == {("L2", "missing_email"), ("L3", "invalid_email"), ("L1", "duplicate_lead_id")}
    assert clean[0]["lead_status"] == "new" and "phone_incomplete" in clean[0]["flags"]


def act(i, lid, t, d): return {"activity_id": i, "lead_id": lid, "activity_type": t, "activity_date": d}


def test_activities_future_orphan_parent_and_duplicates():
    rows = [act("A1", "L1", "web_visit", "2026-11-16"), act("A2", "L1", "demo_request", "2026-12-01"),
            act("A3", "L9", "web_visit", "2026-11-01"), act("A4", "L8", "web_visit", "2026-11-01"),
            act("A1", "L1", "web_visit", "16-Nov-2026"),             # same record, other date format
            act("A5", "L1", "call", "99/99/2026")]
    clean, rej, merged = clean_activities(rows, {"L1"}, {"L8"}, AS_OF)
    assert [c["activity_id"] for c in clean] == ["A1"] and merged == 1
    assert {i: r for i, r, _ in rej} == {"A2": "future_dated", "A3": "orphan_activity",
                                         "A4": "parent_lead_rejected", "A5": "bad_date"}


def test_orders_contract_before_order_and_orphan():
    rows = [{"order_id": "O1", "lead_id": "L1", "order_date": "2026-01-01", "amount": "$5,000", "contract_end_date": "2025-01-01"},
            {"order_id": "O2", "lead_id": "LX", "order_date": "2026-01-01", "amount": "5000", "contract_end_date": "2027-01-01"},
            {"order_id": "O3", "lead_id": "L1", "order_date": "2026-01-01", "amount": "5000", "contract_end_date": "2027-01-01"}]
    clean, rej = clean_orders(rows, {"L1"}, set())
    assert [c["order_id"] for c in clean] == ["O3"]
    assert {i: r for i, r, _ in rej} == {"O1": "contract_end_before_order", "O2": "orphan_order"}
