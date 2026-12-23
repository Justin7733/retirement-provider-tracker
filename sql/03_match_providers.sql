-- STEP 3: Work out which provider each row means.
-- About one row in five has no tax ID, and one firm can appear under hundreds of spellings.
-- Order of trust: the tax ID, then an exact cleaned name that nearly always has the same ID.
-- Near-matches are NOT applied: in our test they were wrong too often. They go on a review list.
SET search_path = next, public;

CREATE TABLE provider_row AS
SELECT p.form_year, p.ack_id, p.row_order::int AS row_order,
       p.provider_other_name AS name_as_filed,
       public.name_key(p.provider_other_name) AS name_key,
       public.good_ein(p.provider_other_ein) AS filed_ein,
       coalesce(p.provider_other_direct_comp_amt::numeric, 0) AS direct_paid,
       coalesce(p.prov_other_tot_ind_comp_amt::numeric, 0) AS indirect_paid,
       EXISTS (SELECT FROM raw.provider_code c                  -- 15 and 64 are the official
               WHERE c.form_year = p.form_year AND c.ack_id = p.ack_id    -- recordkeeping codes
                 AND c.row_order = p.row_order AND c.service_code IN ('15', '64')) AS is_recordkeeper
FROM raw.provider p;

-- Which tax ID does each name usually carry?
CREATE TABLE usual_ein AS
SELECT name_key, ein, uses FROM (
  SELECT name_key, filed_ein AS ein, count(*) AS uses,
         count(*)::numeric / sum(count(*)) OVER (PARTITION BY name_key) AS share,
         row_number() OVER (PARTITION BY name_key ORDER BY count(*) DESC, filed_ein) AS place
  FROM provider_row WHERE filed_ein IS NOT NULL AND name_key IS NOT NULL
  GROUP BY 1, 2) t
WHERE place = 1 AND uses >= 3 AND share >= 0.9;

-- How many of the nine digits differ? One to three, on an ID almost nobody uses, looks like a typo.
CREATE OR REPLACE FUNCTION public.digits_off(a text, b text) RETURNS int
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
  SELECT count(*)::int FROM generate_series(1, 9) i WHERE substr(a, i, 1) <> substr(b, i, 1)
$$;

CREATE TABLE provider_match AS
WITH id_uses AS (SELECT filed_ein, count(*) AS uses FROM provider_row WHERE filed_ein IS NOT NULL GROUP BY 1),
judged AS (
  SELECT r.form_year, r.ack_id, r.row_order, r.name_key, r.filed_ein, u.ein AS usual,
         CASE WHEN r.filed_ein IS NULL AND u.ein IS NOT NULL THEN 'name'
              WHEN r.filed_ein IS NULL AND r.name_key IS NOT NULL THEN 'name only'
              WHEN r.filed_ein IS NULL THEN 'unknown'
              WHEN i.uses <= 2 AND u.uses >= 10 AND public.digits_off(r.filed_ein, u.ein) BETWEEN 1 AND 3
                THEN 'mistyped id'
              ELSE 'tax id' END AS method
  FROM provider_row r
  LEFT JOIN usual_ein u USING (name_key)
  LEFT JOIN id_uses i USING (filed_ein))
SELECT form_year, ack_id, row_order, method,
       CASE method WHEN 'tax id' THEN filed_ein
                   WHEN 'name only' THEN 'NAME:' || name_key
                   WHEN 'unknown' THEN 'UNKNOWN'
                   ELSE usual END AS provider_key
FROM judged;

CREATE TEMP TABLE family (family text, name_pattern text, why text);
\copy family FROM 'seeds/provider_families.csv' WITH (FORMAT csv, HEADER)

-- One line per provider. provider_group joins companies of one firm: by the short hand-written
-- family list, or because their most common cleaned name is identical.
CREATE TABLE provider AS
WITH named AS (
  SELECT m.provider_key, count(*) AS rows_filed, count(DISTINCT r.name_as_filed) AS spellings,
         mode() WITHIN GROUP (ORDER BY r.name_as_filed) AS display_name,
         mode() WITHIN GROUP (ORDER BY r.name_key) AS main_name
  FROM provider_match m JOIN provider_row r USING (form_year, ack_id, row_order)
  GROUP BY 1)
SELECT row_number() OVER (ORDER BY provider_key)::int AS provider_id, n.*,
       coalesce(f.family, n.main_name, 'UNKNOWN') AS provider_group
FROM named n
LEFT JOIN LATERAL (SELECT family FROM family WHERE n.main_name ~ name_pattern LIMIT 1) f ON true;
ALTER TABLE provider ADD PRIMARY KEY (provider_id), ADD UNIQUE (provider_key);

-- For a person to look at: unmatched names that resemble a known provider.
CREATE INDEX ON usual_ein USING gin (name_key gin_trgm_ops);
ANALYZE usual_ein; ANALYZE provider;
SET pg_trgm.similarity_threshold = 0.8;
CREATE TABLE review_list AS
SELECT p.display_name AS unmatched_name, p.rows_filed, b.name_key AS looks_like, b.ein AS its_tax_id,
       round(b.score::numeric, 2) AS score
FROM provider p
CROSS JOIN LATERAL (SELECT u.name_key, u.ein, similarity(u.name_key, p.main_name) AS score
                    FROM usual_ein u WHERE u.name_key % p.main_name
                    ORDER BY score DESC, u.uses DESC LIMIT 1) b
WHERE p.provider_key LIKE 'NAME:%' AND p.rows_filed >= 3;
