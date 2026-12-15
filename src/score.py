def lead_score(activities, cfg, as_of):
    """activities: iterable of (type, date). Exponential recency decay, per-type cap, total cap."""
    sc = cfg["score"]
    per = {}
    for typ, d in activities:
        age = max((as_of - d).days, 0)
        per[typ] = per.get(typ, 0.0) + sc["weights"][typ] * 0.5 ** (age / sc["half_life_days"])
    total = sum(min(v, sc["type_caps"][t]) for t, v in per.items())
    return round(min(total, sc["total_cap"]), 1)
