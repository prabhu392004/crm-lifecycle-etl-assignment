# Decisions, assumptions and trade-offs

## What I found in the data (profiled, not assumed)
- **Dates are day-first.** `11/08/2026` on opportunity P00002 lines up with order O00002 dated `2026-08-11`, which confirms DD/MM/YYYY.
  Parsing is strict (three formats, valid calendar dates) and `%b` is parsed by hand so it does not depend on locale.
- **10 re-captured leads were merged by email** (L9000-L9009 are upper-case/padded copies created 12-15 Nov of people already in the file).
  L9004 matched L0027 and L9008 matched L0050 - neither was visible in a partial sample. Survivor = earliest created_date; blanks are filled
  from the others; lead_status comes from the newest record. Activities, orders, opportunities and tickets are remapped to the survivor
  *before* scoring and routing (lead_id_map table), so e.g. L0133's two new engagements count towards L0133, a customer.
- **Names are never a match key** (three different "Hana Patel" with different emails and companies).
- **Rejected, with reasons (27 rows, all in output/rejects.csv):** 5 `missing_email` (L8000-8004 anonymous visitors), 4 `invalid_email`
  (L8500-8503), 4 `future_dated` activities (all demo requests - the highest-weight type), 6 `orphan_activity`, 5 `parent_lead_rejected`
  (activities of rejected leads - kept distinct from orphans), 2 `orphan_order`, 1 `orphan_ticket`. 6 exact repeated activity rows
  are collapsed and counted as merged duplicates, not rejected.
- **Not a problem, contrary to what the dictionary warns:** every amount, order date, contract end, close date and ticket field parsed;
  no contract ends before its order. The cleaning rules for those exist and are tested, but did not trigger on this extract.
- **Flagged, not rejected:** 129 leads with no usable phone (placeholder `12345`, blank, or fake 555 numbers), 12 with no company_size.
  Email is the identifier, so a missing phone does not justify dropping a lead. Country is mapped to ISO codes; nothing was unmapped.

## Needs a human (important)
- **Orphans with money or risk attached:** orders O00067 and O00068 (leads L7771, L7772; $18,000, contracts to 2027-09-12) and **an open
  High-severity ticket T00082 for L7773** have no lead record. I quarantined them rather than invent leads, but the ticket is an
  unattended service issue and the orders are real revenue. They need a business owner before the next run. A stub-lead rule is the likely fix.
- **Anonymous visitors (L8000-8004)** have genuine web visits but no identity; rejected under "no person identifier". With more time they
  would go to a separate anonymous-visitor table for later identity resolution instead of the reject file.

## Calibration (so thresholds are evidence, not guesses)
- Lead scores of non-customers form clear clusters: 86 leads below 10, ~30 between 20 and 37, nothing between 37 and 58, then the SQL cluster
  from 58 up. **SQL = 60** sits in the empty gap, so any value from 40 to 58 gives the same result; 60 matches the brief's example.
- **MQL = 20**, not 30: a first run with 30 cut through a continuous band (23 to 36) of engaged-but-no-sales-intent leads and put
  near-identical leads in different stages. The natural break is at about 20.
- **If SQL moves 60 -> 70, 8 leads drop from SQL to MQL.** Because rules_version is stored on every row and snapshot, that change would
  be visible and old snapshots are untouched.

## Judgment calls
- A kept record with no valid email is allowed only if it owns an order or open opportunity (dropping a paying customer is worse than a
  weak key). None occurred in this extract; the path is covered by a test.
- Disqualified leads go to a "Suppressed (no queue)" file so that every lead still lands in exactly one team and nothing is lost.
- Q4 counts customers as "SQL or better", so a source with many converted customers scores well. That is deliberate (they did qualify) but
  worth stating; a version restricted to leads created in the last N months would be fairer for recent sources.
- Open opportunities were never held by customers in this data, so there is no upsell path; Account Management is the placeholder.
- `lead_status = Working/Qualified` does not by itself change the stage; 26 'Qualified' leads are SQL and 23 are Opportunity because of their activity and deals.

## With more time
Incremental loads keyed on updated-at; a rule table in the warehouse instead of JSON; contract-level renewal tracking for early renewals;
fuzzy duplicate detection for shared mailboxes; flag activities dated before the lead's created_date; a dashboard on the snapshot table.
