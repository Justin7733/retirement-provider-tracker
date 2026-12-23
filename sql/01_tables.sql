-- STEP 1: Create the storage. Safe to run again: it never deletes data.
--   raw = the government's rows, kept as text exactly as filed
--   etl = notes about each load and each quality check
--   dw  = the clean, published tables that reports read (steps 2 to 6 build it)
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS etl;

CREATE TABLE IF NOT EXISTS raw.filing (
  form_year int NOT NULL, ack_id text, form_plan_year_begin_date text, form_tax_prd text,
  type_plan_entity_cd text, type_dfe_plan_entity_cd text, final_filing_ind text, plan_name text,
  spons_dfe_pn text, sponsor_dfe_name text, spons_dfe_mail_us_city text, spons_dfe_mail_us_state text,
  spons_dfe_ein text, business_code text, tot_act_rtd_sep_benef_cnt text, type_pension_bnft_code text,
  date_received text);
CREATE TABLE IF NOT EXISTS raw.finance (
  form_year int NOT NULL, ack_id text, tot_assets_eoy_amt text, tot_liabilities_eoy_amt text,
  net_assets_boy_amt text, net_assets_eoy_amt text, tot_income_amt text, tot_expenses_amt text,
  net_income_amt text, tot_transfers_to_amt text, tot_transfers_from_amt text);
CREATE TABLE IF NOT EXISTS raw.provider (
  form_year int NOT NULL, ack_id text, row_order text, provider_other_name text, provider_other_ein text,
  provider_other_us_city text, provider_other_us_state text, provider_other_relation text,
  provider_other_direct_comp_amt text, prov_other_tot_ind_comp_amt text);
CREATE TABLE IF NOT EXISTS raw.provider_code (
  form_year int NOT NULL, ack_id text, row_order text, service_code text);

CREATE TABLE IF NOT EXISTS etl.source_file (
  file_name text, form_year int, sha256 text NOT NULL, rows_in_file int NOT NULL, loaded_at timestamptz NOT NULL,
  PRIMARY KEY (file_name, form_year));
CREATE TABLE IF NOT EXISTS etl.check_result (
  checked_at timestamptz NOT NULL DEFAULT now(), check_name text NOT NULL,
  severity text NOT NULL CHECK (severity IN ('stop', 'warn')),   -- stop = do not publish
  problems bigint NOT NULL, allowed bigint NOT NULL,
  passed boolean GENERATED ALWAYS AS (problems <= allowed) STORED);

-- "The Sentinel Benefits Group, L.L.C." and "SENTINEL BENEFITS GROUP LLC" -> "SENTINEL BENEFITS GROUP"
CREATE OR REPLACE FUNCTION public.name_key(name text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT nullif(btrim(regexp_replace(regexp_replace(regexp_replace(regexp_replace(
           replace(upper(name), '&', ' AND '),
           '[.'']', '', 'g'),                                  -- L.L.C. -> LLC
           '[^A-Z0-9]+', ' ', 'g'),                            -- other punctuation -> space
           '^ *THE ', ''),
           '( (INC|INCORPORATED|LLC|LLP|LP|PLLC|PC|CO|COMPANY|CORP|CORPORATION|LTD|LIMITED|NA|AND|USA))+ *$', '')), '')
$$;

-- A usable tax ID has nine digits and is not an obvious filler such as 000000000 or 123456789.
CREATE OR REPLACE FUNCTION public.good_ein(ein text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT CASE WHEN ein ~ '^\d{9}$' AND ein !~ '^(\d)\1{8}$' AND ein NOT IN ('123456789', '987654321')
              THEN ein END
$$;
