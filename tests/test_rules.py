from datetime import date, timedelta
import pytest
from src.config import load_config
from src.rules import classify
from src.score import lead_score

CFG = load_config("config/rules.json")
T = date(2026, 11, 16)


def facts(**kw):
    base = {"is_customer": False, "lead_status": "new", "score": 0.0, "last_activity": T - timedelta(days=5),
            "created_date": T - timedelta(days=30), "company_size": 50, "open_opp": None,
            "closed_lost_no_followup": False, "service_trigger": None, "ltv": 0.0}
    return {**base, **kw}


def cust(end_in, first_ago=300, ltv=10000, **kw):
    return facts(is_customer=True, ltv=ltv, latest_contract_end=T + timedelta(days=end_in),
                 first_order_date=T - timedelta(days=first_ago), **kw)


def route(f): return classify(f, CFG, T)[:3]


def test_service_beats_renewal_and_everything_else():
    f = cust(5, service_trigger="Escalated High-severity ticket T1", open_opp={"stage": "Negotiation", "amount": 9e4})
    assert route(f) == ("Customer - At Risk", "Service", "High")


@pytest.mark.parametrize("end_in,stage,prio", [
    (30, "Customer - Renewal Window", "High"), (31, "Customer - Renewal Window", "Medium"),
    (90, "Customer - Renewal Window", "Medium"), (91, "Customer - Active", "Low"),
    (0, "Customer - Renewal Window", "High"), (-30, "Customer - Renewal Window", "High"),   # overdue grace
    (-31, "Customer - Lapsed", "Low")])
def test_customer_window_boundaries(end_in, stage, prio):
    s, _, p = route(cust(end_in))
    assert (s, p) == (stage, prio)


def test_onboarding_and_value_priority():
    assert route(cust(300, first_ago=10)) == ("Customer - Onboarding", "Customer Success (Onboarding)", "High")
    assert route(cust(300, first_ago=61))[0] == "Customer - Active"
    assert route(cust(-100, ltv=120000)) == ("Customer - Lapsed", "Win-back", "Medium")


def test_customer_ignores_disqualified_status():
    assert route(cust(300, lead_status="disqualified"))[0] == "Customer - Active"


def test_noncustomer_paths():
    assert route(facts(lead_status="disqualified", score=99, open_opp={"stage": "Proposal", "amount": 1}))[0] == "Disqualified"
    assert route(facts(open_opp={"stage": "Proposal", "amount": 60000})) == ("Opportunity", "Enterprise Sales", "High")
    assert route(facts(open_opp={"stage": "Qualification", "amount": 8000})) == ("Opportunity", "Inside Sales", "Low")
    assert route(facts(open_opp={"stage": "Proposal", "amount": 8000}, company_size=1200))[1] == "Enterprise Sales"
    assert route(facts(score=60)) == ("SQL", "Inside Sales", "Medium")
    assert route(facts(score=85, company_size=900)) == ("SQL", "Enterprise Sales", "High")
    assert route(facts(score=59.9))[0] == "MQL"
    assert route(facts(score=19.9))[0] == "Subscriber"


def test_lost_and_dormant_go_to_reactivation():
    assert route(facts(lead_status="lost", last_activity=T - timedelta(days=200))) == ("Lost", "Reactivation", "Low")
    assert route(facts(lead_status="lost", score=70)) == ("Lost", "Reactivation", "Medium")   # re-engaged
    old = T - timedelta(days=200)
    assert route(facts(last_activity=old, created_date=old)) == ("Dormant", "Reactivation", "Low")
    assert route(facts(last_activity=None, created_date=T - timedelta(days=10)))[0] == "Subscriber"


def test_reason_is_human_readable():
    assert "Contract ends in 20 days" in classify(cust(20), CFG, T)[3]


def test_score_decay_caps_and_ordering():
    assert lead_score([("demo_request", T)], CFG, T) == 30.0
    assert lead_score([("demo_request", T - timedelta(days=90))], CFG, T) == 15.0          # half-life
    assert lead_score([("email_open", T)] * 200, CFG, T) == 5.0                             # bot-proof cap
    hot = [("demo_request", T), ("meeting", T), ("call", T), ("call", T), ("form_submit", T), ("web_visit", T)]
    assert lead_score(hot, CFG, T) <= 100
