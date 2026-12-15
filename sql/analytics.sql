-- Part C. Run against output/warehouse.db (SQLite). Results: sql/analytics_results.md
-- Stage/team/priority are one row per de-duplicated lead in lead_lifecycle.
-- Results below are as of 2026-11-16 (rules_version 1.0), embedded as comments.

-- Q1. Leads per lifecycle stage
SELECT stage, COUNT(*) AS leads
FROM lead_lifecycle GROUP BY stage ORDER BY leads DESC;

-- RESULT:
--   stage                     | leads
--   --------------------------+------
--   Subscriber                | 70   
--   MQL                       | 31   
--   SQL                       | 26   
--   Opportunity               | 23   
--   Customer - Active         | 16   
--   Customer - Onboarding     | 15   
--   Customer - Lapsed         | 15   
--   Disqualified              | 11   
--   Dormant                   | 10   
--   Customer - Renewal Window | 9    
--   Lost                      | 7    
--   Customer - At Risk        | 7    

-- Q2. Workload per team and priority
SELECT team, priority, COUNT(*) AS leads
FROM lead_lifecycle
GROUP BY team, priority
ORDER BY team, CASE priority WHEN 'High' THEN 0 WHEN 'Medium' THEN 1 ELSE 2 END;

-- RESULT:
--   team                          | priority | leads
--   ------------------------------+----------+------
--   Account Management            | Medium   | 6    
--   Account Management            | Low      | 10   
--   Customer Success (Onboarding) | High     | 7    
--   Customer Success (Onboarding) | Medium   | 8    
--   Enterprise Sales              | High     | 7    
--   Enterprise Sales              | Medium   | 6    
--   Enterprise Sales              | Low      | 2    
--   Inside Sales                  | High     | 11   
--   Inside Sales                  | Medium   | 17   
--   Inside Sales                  | Low      | 6    
--   Marketing Nurture             | Medium   | 31   
--   Marketing Nurture             | Low      | 70   
--   Reactivation                  | Medium   | 1    
--   Reactivation                  | Low      | 16   
--   Renewals                      | High     | 5    
--   Renewals                      | Medium   | 4    
--   Service                       | High     | 7    
--   Suppressed (no queue)         | Low      | 11   
--   Win-back                      | Medium   | 4    
--   Win-back                      | Low      | 11   

-- Q3. Customer lifetime value inside the renewal window (contract ends within 90 days, or ended <=30 days ago).
--     Measured from contract dates, NOT from stage, so at-risk customers (routed to Service) are still counted.
SELECT COUNT(*)                         AS customers,
       ROUND(SUM(ltv))                  AS ltv_in_renewal_window,
       ROUND(SUM(CASE WHEN stage = 'Customer - At Risk' THEN ltv ELSE 0 END)) AS of_which_held_by_service
FROM lead_lifecycle
WHERE is_customer = 1 AND days_to_contract_end BETWEEN -30 AND 90;

-- RESULT:
--   customers | ltv_in_renewal_window | of_which_held_by_service
--   ----------+-----------------------+-------------------------
--   12        | 423000.0              | 125000.0                

-- Q4. Lead source quality: share of leads that are SQL or better
--     (SQL, Opportunity or any Customer stage), out of all routed leads from that source.
SELECT source,
       COUNT(*) AS leads,
       SUM(CASE WHEN stage IN ('SQL','Opportunity') OR stage LIKE 'Customer%' THEN 1 ELSE 0 END) AS sql_or_better,
       ROUND(100.0 * SUM(CASE WHEN stage IN ('SQL','Opportunity') OR stage LIKE 'Customer%' THEN 1 ELSE 0 END) / COUNT(*), 1) AS pct_sql_or_better
FROM lead_lifecycle
GROUP BY source ORDER BY pct_sql_or_better DESC;

-- RESULT:
--   source      | leads | sql_or_better | pct_sql_or_better
--   ------------+-------+---------------+------------------
--   Paid Search | 34    | 19            | 55.9             
--   Trade Show  | 30    | 16            | 53.3             
--   Referral    | 34    | 17            | 50.0             
--   Website     | 40    | 19            | 47.5             
--   Webinar     | 34    | 15            | 44.1             
--   Outbound    | 32    | 12            | 37.5             
--   Partner     | 36    | 13            | 36.1             

-- Q5. Customers with an open (Open/Pending/Escalated) High-severity ticket, ranked by value
SELECT l.lead_id, l.name, l.company, ROUND(l.ltv) AS ltv, l.days_to_contract_end,
       t.ticket_id, t.status, t.severity, t.opened_date
FROM tickets t
JOIN lead_lifecycle l ON l.lead_id = t.lead_id
WHERE l.is_customer = 1 AND t.severity = 'high' AND t.status IN ('open','pending','escalated')
ORDER BY l.ltv DESC, t.opened_date;

-- RESULT:
--   lead_id | name        | company              | ltv      | days_to_contract_end | ticket_id | status    | severity | opened_date
--   --------+-------------+----------------------+----------+----------------------+-----------+-----------+----------+------------
--   L0118   | Isha Kapoor | Pioneer Finance 91   | 120000.0 | 359                  | T00042    | open      | high     | 2026-11-11 
--   L0175   | Nina Mehta  | Summit Labs 79       | 60000.0  | 12                   | T00065    | open      | high     | 2026-11-06 
--   L0139   | Emma Singh  | Apex Foods 36        | 60000.0  | 29                   | T00053    | escalated | high     | 2026-11-11 
--   L0228   | Hana Khan   | Apex Health 48       | 24000.0  | -105                 | T00079    | escalated | high     | 2026-11-11 
--   L0133   | Rohan Brown | Cedar Studio 72      | 12000.0  | -70                  | T00049    | escalated | high     | 2026-11-09 
--   L0037   | Kabir Roy   | Pioneer Logistics 58 | 5000.0   | -268                 | T00017    | open      | high     | 2026-11-09 
--   L0123   | Dev Patel   | North Finance 65     | 5000.0   | 35                   | T00044    | open      | high     | 2026-11-14 
