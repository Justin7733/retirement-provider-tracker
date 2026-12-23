-- STEP 4: Who was paid by each plan, and which plans changed recordkeeper?
SET search_path = next, public;

CREATE TABLE provider_payment AS
SELECT r.form_year, f.plan_id, r.ack_id, r.row_order, p.provider_id, m.method AS matched_by,
       r.is_recordkeeper, r.direct_paid, r.indirect_paid
FROM provider_row r
JOIN provider_match m USING (form_year, ack_id, row_order)
JOIN filing f ON f.ack_id = r.ack_id                 -- only the filing we kept for each plan
JOIN provider p ON p.provider_key = m.provider_key;
ALTER TABLE provider_payment ADD PRIMARY KEY (ack_id, row_order),
  ADD FOREIGN KEY (ack_id) REFERENCES filing, ADD FOREIGN KEY (provider_id) REFERENCES provider;
CREATE INDEX ON provider_payment (plan_id, form_year);
CREATE INDEX ON provider_payment (provider_id);

-- The recordkeepers of each retirement plan, as one list per year (a plan can report several).
CREATE TABLE recordkeeper_year AS
SELECT pp.plan_id, pp.form_year, array_agg(DISTINCT p.provider_group ORDER BY p.provider_group) AS recordkeepers
FROM provider_payment pp
JOIN provider p USING (provider_id)
JOIN filing f USING (ack_id)
WHERE pp.is_recordkeeper AND f.is_retirement AND p.provider_key <> 'UNKNOWN'
GROUP BY 1, 2;
ALTER TABLE recordkeeper_year ADD PRIMARY KEY (plan_id, form_year);

-- Compare each year with the next one. A plan missing from either year is left out:
-- a missing report is not proof that anybody left.
CREATE TABLE recordkeeper_change AS
SELECT a.plan_id, a.form_year AS from_year, b.form_year AS to_year,
       a.recordkeepers AS before, b.recordkeepers AS after,
       CASE WHEN a.recordkeepers && b.recordkeepers THEN 'stayed'
            WHEN EXISTS (SELECT FROM unnest(a.recordkeepers) x, unnest(b.recordkeepers) y
                         WHERE similarity(x, y) >= 0.5 OR split_part(x, ' ', 1) = split_part(y, ' ', 1))
              THEN 'possible rename'
            ELSE 'switched' END AS result
FROM recordkeeper_year a
JOIN recordkeeper_year b ON b.plan_id = a.plan_id AND b.form_year = a.form_year + 1;

-- When a large part of one firm's plans all move to the same new name, that is usually a merger
-- or a paperwork change, not hundreds of employers choosing a new provider.
CREATE VIEW mass_move AS
WITH moves AS (SELECT from_year, x AS from_group, y AS to_group, count(*) AS plans
               FROM recordkeeper_change, unnest(before) x, unnest(after) y
               WHERE result <> 'stayed' GROUP BY 1, 2, 3),
base AS (SELECT from_year, x AS from_group, count(*) AS plans
         FROM recordkeeper_change, unnest(before) x GROUP BY 1, 2)
SELECT m.from_year, m.from_group, m.to_group, m.plans, b.plans AS plans_before,
       round(100.0 * m.plans / b.plans, 1) AS percent_moved
FROM moves m JOIN base b USING (from_year, from_group)
WHERE m.plans >= 10 AND m.plans >= 0.25 * b.plans;

CREATE VIEW true_switch AS
SELECT c.* FROM recordkeeper_change c
WHERE c.result = 'switched'
  AND NOT EXISTS (SELECT FROM mass_move m WHERE m.from_year = c.from_year
                  AND m.from_group = ANY (c.before) AND m.to_group = ANY (c.after));

CREATE VIEW provider_scorecard AS
WITH base AS (SELECT from_year, x AS provider_group, count(*) AS plans_before
              FROM recordkeeper_change, unnest(before) x GROUP BY 1, 2),
lost AS (SELECT from_year, x AS provider_group, count(*) AS lost FROM true_switch, unnest(before) x GROUP BY 1, 2),
won  AS (SELECT from_year, x AS provider_group, count(*) AS won FROM true_switch, unnest(after) x GROUP BY 1, 2),
-- Filed again but named no recordkeeper at all. Some of these left too; the form cannot tell us.
silent AS (SELECT a.form_year AS from_year, x AS provider_group, count(*) AS unclear
           FROM recordkeeper_year a JOIN filing f ON f.plan_id = a.plan_id AND f.form_year = a.form_year + 1
           LEFT JOIN recordkeeper_year b ON b.plan_id = a.plan_id AND b.form_year = a.form_year + 1
           CROSS JOIN unnest(a.recordkeepers) x WHERE b.plan_id IS NULL GROUP BY 1, 2)
SELECT from_year, from_year + 1 AS to_year, provider_group, coalesce(plans_before, 0) AS plans_before,
       coalesce(won, 0) AS won, coalesce(lost, 0) AS lost, coalesce(won, 0) - coalesce(lost, 0) AS net,
       round(100.0 * coalesce(lost, 0) / nullif(plans_before, 0), 1) AS percent_lost,
       coalesce(unclear, 0) AS unclear
FROM base FULL JOIN lost USING (from_year, provider_group) FULL JOIN won USING (from_year, provider_group)
LEFT JOIN silent USING (from_year, provider_group);
