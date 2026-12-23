-- STEP 5: Is the data good enough to publish? Every result is saved in etl.check_result.
-- "stop" checks block publishing. "warn" checks point at oddities in the filings themselves.
SET search_path = next, public;

CREATE TEMP TABLE result AS
WITH loaded AS (
  SELECT 'F_5500' AS file_name, form_year, count(*) AS n FROM raw.filing GROUP BY 2
  UNION ALL SELECT 'F_SCH_H', form_year, count(*) FROM raw.finance GROUP BY 2
  UNION ALL SELECT 'F_SCH_C_PART1_ITEM2', form_year, count(*) FROM raw.provider GROUP BY 2
  UNION ALL SELECT 'F_SCH_C_PART1_ITEM2_CODES', form_year, count(*) FROM raw.provider_code GROUP BY 2)
SELECT * FROM (VALUES
  ('every file loaded completely', 'stop', (SELECT count(*) FROM etl.source_file s FULL JOIN loaded l
     USING (file_name, form_year) WHERE s.rows_in_file IS DISTINCT FROM l.n), 0),
  ('every year has all four files', 'stop', (SELECT count(*) FROM (SELECT form_year FROM etl.source_file
     GROUP BY 1 HAVING count(*) <> 4) t), 0),
  ('no filing appears twice', 'stop', (SELECT count(*) - count(DISTINCT ack_id) FROM raw.filing), 0),
  ('every provider row belongs to a filing', 'stop', (SELECT count(*) FROM raw.provider p
     WHERE NOT EXISTS (SELECT FROM raw.filing f WHERE f.ack_id = p.ack_id)), 0),
  ('every service code belongs to a provider row', 'stop', (SELECT count(*) FROM raw.provider_code c
     LEFT JOIN raw.provider p USING (form_year, ack_id, row_order) WHERE p.ack_id IS NULL), 0),
  ('payments add up to the raw file, in dollars', 'stop', (SELECT abs(
     (SELECT sum(coalesce(p.provider_other_direct_comp_amt::numeric, 0) + coalesce(p.prov_other_tot_ind_comp_amt::numeric, 0))
        FROM raw.provider p JOIN filing f USING (ack_id))
     - (SELECT sum(direct_paid + indirect_paid) FROM provider_payment))::bigint), 0),
  ('no year shrank by more than 15%', 'stop', (SELECT count(*) FROM (SELECT n, lag(n) OVER
     (PARTITION BY file_name ORDER BY form_year) AS before FROM loaded) t WHERE n < 0.85 * before), 0),
  ('rows whose provider is unknown', 'warn', (SELECT count(*) FROM provider_match WHERE method = 'unknown'), 1000),
  ('negative payments', 'warn', (SELECT count(*) FROM provider_payment WHERE direct_paid < 0 OR indirect_paid < 0), 0),
  ('assets do not roll forward (off by over $10)', 'warn', (SELECT count(*) FROM raw.finance WHERE abs(
     coalesce(net_assets_boy_amt::numeric, 0) + coalesce(net_income_amt::numeric, 0)
     + coalesce(tot_transfers_to_amt::numeric, 0) - coalesce(tot_transfers_from_amt::numeric, 0)
     - coalesce(net_assets_eoy_amt::numeric, 0)) > 10), 0)
) t(check_name, severity, problems, allowed);

INSERT INTO etl.check_result (check_name, severity, problems, allowed)
SELECT check_name, severity, problems, allowed FROM result;

\pset footer off
SELECT check_name, CASE WHEN problems <= allowed THEN 'ok' WHEN severity = 'stop' THEN 'STOP' ELSE 'look' END AS result,
       problems FROM result;

DO $$ BEGIN
  IF EXISTS (SELECT FROM result WHERE severity = 'stop' AND problems > allowed) THEN
    RAISE EXCEPTION 'A required check failed, so nothing was published.';
  END IF;
END $$;
