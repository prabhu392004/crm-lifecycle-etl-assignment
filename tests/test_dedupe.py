from datetime import date
from src.dedupe import dedupe_leads, remap


def L(i, email, created, status="new", phone=None):
    return {"lead_id": i, "email": email, "created_date": created, "lead_status": status, "phone": phone,
            "company_size": None, "flags": []}


def test_merge_on_email_only_and_remap_children():
    leads = [L("L2", "a@x.com", date(2026, 11, 12), "converted"), L("L1", "a@x.com", date(2026, 1, 1), "new", "999"),
             L("L3", "b@x.com", date(2026, 1, 1)), L("L4", None, date(2026, 1, 1)), L("L5", None, date(2026, 1, 1))]
    surv, idm = dedupe_leads(leads)
    assert len(surv) == 4                                  # no-email rows are never merged with each other
    a = next(s for s in surv if s["lead_id"] == "L1")
    assert idm["L2"] == "L1" and a["lead_status"] == "converted" and a["phone"] == "999"
    assert sorted(a["merged_ids"]) == ["L1", "L2"]
    acts = remap([{"lead_id": "L2"}, {"lead_id": "L3"}], idm)
    assert [x["lead_id"] for x in acts] == ["L1", "L3"]
