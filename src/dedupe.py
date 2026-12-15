"""Lead de-duplication on cleaned email (the only person identifier) and child-id remap."""
from datetime import date


def dedupe_leads(leads):
    """Returns (survivors, id_map). Survivor = earliest created_date (ties: lowest id).
    Blanks are filled from later records; lead_status comes from the newest record."""
    groups = {}
    for l in leads:
        groups.setdefault(l["email"] or f"noemail:{l['lead_id']}", []).append(l)
    survivors, id_map = [], {}
    for g in groups.values():
        g.sort(key=lambda r: (r["created_date"] or date.max, r["lead_id"]))
        s = dict(g[0])
        s["flags"] = list(s["flags"])
        for o in g[1:]:
            for k, v in o.items():
                if k in ("flags", "lead_status"): continue
                if s.get(k) in (None, "", "UNKNOWN") and v not in (None, "", "UNKNOWN"):
                    s[k] = v
        newest = max(g, key=lambda r: (r["created_date"], r["lead_id"]))
        s["lead_status"] = newest["lead_status"]
        s["merged_ids"] = [r["lead_id"] for r in g]
        if len(g) > 1: s["flags"].append(f"merged_{len(g)}_records")
        for r in g: id_map[r["lead_id"]] = s["lead_id"]
        survivors.append(s)
    return survivors, id_map


def remap(rows, id_map):
    for r in rows: r["lead_id"] = id_map[r["lead_id"]]
    return rows
