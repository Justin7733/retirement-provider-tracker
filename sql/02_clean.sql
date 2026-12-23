-- STEP 2: Turn the text into real plans and filings.
-- Everything is built in a side area called "next". The live tables in "dw" stay as they are
-- until every check has passed (step 6 swaps them).
DROP SCHEMA IF EXISTS next CASCADE;
CREATE SCHEMA next;
SET search_path = next, public;

-- One plan = the employer's tax ID + the plan number. Pooled investment funds also file this
-- form (type_dfe_plan_entity_cd is filled in for them); they are not employer plans, so they stay out.
CREATE TABLE filing AS
SELECT DISTINCT ON (f.form_year, f.spons_dfe_ein, f.spons_dfe_pn)
       f.form_year, f.ack_id,
       f.spons_dfe_ein || '-' || f.spons_dfe_pn AS plan_id,
       f.plan_name, f.sponsor_dfe_name AS sponsor, f.spons_dfe_mail_us_city AS city,
       f.spons_dfe_mail_us_state AS state,
       f.type_pension_bnft_code IS NOT NULL AS is_retirement,
       f.tot_act_rtd_sep_benef_cnt::numeric::int AS participants,
       round(h.net_assets_eoy_amt::numeric) AS net_assets,
       f.form_tax_prd::date AS year_end
FROM raw.filing f
LEFT JOIN raw.finance h USING (form_year, ack_id)
WHERE f.type_dfe_plan_entity_cd IS NULL
-- A plan can file twice for one form year (a short year, a correction). Keep the last period,
-- then the last one received.
ORDER BY f.form_year, f.spons_dfe_ein, f.spons_dfe_pn,
         f.form_tax_prd DESC NULLS LAST, f.date_received DESC NULLS LAST, f.ack_id DESC;

ALTER TABLE filing ADD PRIMARY KEY (ack_id), ADD UNIQUE (plan_id, form_year);
ANALYZE filing;
