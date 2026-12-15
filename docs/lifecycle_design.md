# Part A - Lifecycle design

**Principle:** the stage is derived from facts (orders, tickets, opportunities, activity), never from the
rep-maintained `lead_status`. `lead_status` is used for only two things: Disqualified (a hard stop) and Lost.
Rules run top to bottom and the **first match wins**, so precedence is the order below.
All numbers are in `config/rules.json`. Today = 2026-11-16.

## Customers (at least one valid order)
| # | Stage | Entry condition | Team | Priority |
|---|---|---|---|---|
| 1 | Customer - At Risk | any ticket Escalated, or High severity and Open/Pending | Service | High |
| 2 | Customer - Renewal Window | latest contract end is within 90 days ahead, or up to 30 days overdue | Renewals | High if <= 30 days, else Medium |
| 3 | Customer - Lapsed | latest contract ended more than 30 days ago | Win-back | Medium if LTV >= $50k, else Low |
| 4 | Customer - Onboarding | first order <= 60 days ago | Customer Success (Onboarding) | High if <= 14 days, else Medium |
| 5 | Customer - Active | none of the above | Account Management | Medium if LTV >= $50k, else Low |

## Non-customers
| # | Stage | Entry condition | Team | Priority |
|---|---|---|---|---|
| 6 | Disqualified | lead_status = disqualified | Suppressed (no queue) | Low |
| 7 | Opportunity | any open opportunity (Qualification, Proposal, Negotiation) | Enterprise Sales if amount >= $50k or company size >= 500, else Inside Sales | High: Negotiation or >= $50k; Medium: Proposal; Low: Qualification |
| 8 | Lost | lead_status = lost, or last opp Closed Lost with no activity since | Reactivation | Medium if re-engaged (score >= SQL or activity in last 14 days), else Low |
| 9 | SQL | score >= 60 | Inside Sales (Enterprise if company size >= 500) | High if >= 80 |
| 10 | MQL | 20 <= score < 60 | Marketing Nurture | Medium |
| 11 | Subscriber | score < 20, touched in the last 90 days | Marketing Nurture | Low |
| 12 | Dormant | no activity or creation in over 90 days | Reactivation | Low |

**Lead score** (0-100): per-activity weight, halved every 90 days, summed per type, each type capped, total capped at 100.
Weights: demo_request 30, meeting 25, call 15, form_submit 10, web_visit 3, email_open 1. Caps per type: 30, 25, 30, 20, 15, 5.
The weights follow buying intent (a demo request or meeting is a person asking to talk; an email open is nearly free).
Caps stop volume masquerading as intent: 200 email opens can add at most 5 points, and forms+visits+opens alone
top out around 40, so an engaged-but-silent lead can reach MQL but never SQL. Future-dated activities do not score.

## Why this ownership and precedence
- **Service first.** The brief's own complaint is customers with escalated tickets receiving sales emails. An unresolved problem
  makes every commercial contact worse, so it outranks renewals. The cost is that a renewal due in days can wait on Service;
  Service's queue carries the contract end date so they can see it.
- **Renewals before Win-back / Onboarding / Active** because it is dated, revenue-critical work. The 30-day overdue grace keeps a
  just-lapsed customer with Renewals rather than moving them to a cold win-back campaign.
- **Win-back vs Reactivation are different people.** Win-back = former *customers* whose contract lapsed. Reactivation = people who
  never bought (Lost or Dormant). Separating them avoids two teams chasing the same record with different pitches.
- **Customers ignore lead_status.** A paying customer marked Disqualified is still a customer.
- **Opportunity above SQL** because a rep already owns a live deal; scoring them again would double-queue them.
- **Exactly one stage per lead** by construction, because of first-match precedence.

## Business rules I had to assume (to confirm)
1. *Open High-severity or Escalated tickets override a renewal that is days away.* -> Should Renewals still call a customer whose
   renewal is under 14 days away while a critical ticket is open?
2. *The renewal window is 90 days with a 30-day overdue grace.* -> What lead time does Renewals actually need, and how long after
   expiry is a customer still "renewing" rather than "lost"?
3. *A customer's contract end is the latest contract_end_date across all their orders.* -> Do early renewals and multi-year or
   overlapping contracts follow that rule, or is there a contract-level status we should use?
4. *Dormant means 90 days with no touch; Lost leads with activity in the last 14 days are "re-engaged".* -> Are those the right cut-offs, and who owns a Lost lead who asks for a demo?
5. *Enterprise means amount >= $50k or company size >= 500.* -> What is the real Enterprise boundary, given company_size is blank for about 5% of leads?
6. *Two records with the same email are the same person; names never match.* -> Is email always unique per person, or can shared mailboxes (info@, sales@) occur?
