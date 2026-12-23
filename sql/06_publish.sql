-- STEP 6: Go live. The new tables replace the old ones in one moment, or not at all.
SET lock_timeout = '30s';
BEGIN;
DROP SCHEMA IF EXISTS dw CASCADE;
ALTER SCHEMA next RENAME TO dw;
COMMIT;
