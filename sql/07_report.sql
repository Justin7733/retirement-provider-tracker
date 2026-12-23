-- STEP 7: The answers, on screen and as spreadsheets in the reports folder.
\pset footer off
\echo
\echo === How big is this? ===
SELECT form_year, count(*) AS plans, count(*) FILTER (WHERE is_retirement) AS retirement_plans,
       (SELECT count(*) FROM dw.provider_payment p WHERE p.form_year = f.form_year) AS provider_rows
FROM dw.filing f GROUP BY 1 ORDER BY 1;

\echo === What happened to retirement plans that named a recordkeeper in both years? ===
SELECT from_year, count(*) AS plans_compared, count(*) FILTER (WHERE result = 'stayed') AS stayed,
       (SELECT count(*) FROM dw.true_switch t WHERE t.from_year = c.from_year) AS switched,
       count(*) FILTER (WHERE result = 'switched')
         - (SELECT count(*) FROM dw.true_switch t WHERE t.from_year = c.from_year) AS part_of_a_mass_move,
       count(*) FILTER (WHERE result = 'possible rename') AS possible_rename
FROM dw.recordkeeper_change c GROUP BY 1 ORDER BY 1;

\echo === Who won and lost plans? (providers with 100+ plans, mass moves left out) ===
(SELECT * FROM dw.provider_scorecard WHERE plans_before >= 100 ORDER BY net DESC LIMIT 8)
UNION ALL
(SELECT * FROM dw.provider_scorecard WHERE plans_before >= 100 ORDER BY net LIMIT 8)
ORDER BY net DESC;

\echo unclear = filed the next year but named no recordkeeper, so a loss may be hiding there.
\echo
\echo === Mass moves: probably mergers or paperwork changes ===
SELECT * FROM dw.mass_move ORDER BY plans DESC;

\echo === Sentinel Group (MA) ===
SELECT f.form_year, count(DISTINCT f.plan_id) AS plans_naming_sentinel,
       count(DISTINCT f.plan_id) FILTER (WHERE pp.is_recordkeeper) AS as_recordkeeper,
       count(DISTINCT r.name_as_filed) AS spellings, sum(pp.direct_paid) AS paid_directly_by_plans
FROM dw.provider_payment pp JOIN dw.provider p USING (provider_id) JOIN dw.filing f USING (ack_id)
JOIN dw.provider_row r USING (ack_id, row_order)
WHERE p.provider_group = 'Sentinel Group (MA)' GROUP BY 1 ORDER BY 1;
SELECT * FROM dw.provider_scorecard WHERE provider_group = 'Sentinel Group (MA)';

\copy (SELECT * FROM dw.provider_scorecard WHERE plans_before >= 10 ORDER BY from_year, plans_before DESC) TO 'reports/provider_scorecard.csv' WITH (FORMAT csv, HEADER)
\copy (SELECT f.sponsor, f.plan_name, f.city, f.state, f.participants, f.net_assets, t.from_year, t.to_year, array_to_string(t.before, '; ') AS before, array_to_string(t.after, '; ') AS after FROM dw.true_switch t JOIN dw.filing f ON f.plan_id = t.plan_id AND f.form_year = t.to_year ORDER BY f.net_assets DESC NULLS LAST) TO 'reports/switched_plans.csv' WITH (FORMAT csv, HEADER)
\copy (SELECT * FROM dw.review_list ORDER BY rows_filed DESC) TO 'reports/names_to_review.csv' WITH (FORMAT csv, HEADER)
\copy (SELECT outcome, plans FROM (SELECT 1 AS n, 'Stayed' AS outcome, count(*) FILTER (WHERE result = 'stayed') AS plans FROM dw.recordkeeper_change UNION ALL SELECT 2, 'Switched', (SELECT count(*) FROM dw.true_switch) UNION ALL SELECT 3, 'Merger-style move', count(*) FILTER (WHERE result = 'switched') - (SELECT count(*) FROM dw.true_switch) FROM dw.recordkeeper_change UNION ALL SELECT 4, 'Possible rename', count(*) FILTER (WHERE result = 'possible rename') FROM dw.recordkeeper_change) t ORDER BY n) TO 'reports/outcomes.csv' WITH (FORMAT csv, HEADER)
\copy (SELECT from_group || ' to ' || to_group AS move, * FROM dw.mass_move ORDER BY plans DESC) TO 'reports/mass_moves.csv' WITH (FORMAT csv, HEADER)
\echo Saved five spreadsheets in the reports folder: provider_scorecard, switched_plans, names_to_review, outcomes, mass_moves.
