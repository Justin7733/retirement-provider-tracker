-- STEP 8: How far can the name matching be trusted?
-- Learn names from the oldest year only, hide the tax IDs of the newest year, guess, then compare.
\pset footer off
WITH years AS (SELECT min(form_year) AS old, max(form_year) AS new FROM dw.provider_row),
learned AS (
  SELECT name_key, ein FROM (
    SELECT name_key, filed_ein AS ein, count(*) AS uses,
           count(*)::numeric / sum(count(*)) OVER (PARTITION BY name_key) AS share,
           row_number() OVER (PARTITION BY name_key ORDER BY count(*) DESC, filed_ein) AS place
    FROM dw.provider_row, years WHERE form_year = old AND filed_ein IS NOT NULL AND name_key IS NOT NULL
    GROUP BY 1, 2) t WHERE place = 1 AND uses >= 3 AND share >= 0.9)
SELECT count(*) AS rows_with_hidden_id, count(l.ein) AS guessed,
       round(100.0 * count(l.ein) / count(*), 1) AS percent_guessed,
       round(100.0 * count(*) FILTER (WHERE l.ein = r.filed_ein) / count(l.ein), 1) AS percent_right
FROM dw.provider_row r CROSS JOIN years LEFT JOIN learned l USING (name_key)
WHERE r.form_year = years.new AND r.filed_ein IS NOT NULL;

SELECT method AS matched_by, count(*) AS rows, round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS percent
FROM dw.provider_match GROUP BY 1 ORDER BY 2 DESC;
