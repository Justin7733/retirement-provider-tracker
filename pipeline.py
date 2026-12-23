"""Retirement Plan Provider Tracker: download, load, check, build, publish.

    python pipeline.py                    2023 and 2024
    python pipeline.py --years 2022 2023 2024      add a year (a backfill)
    python pipeline.py --force            reload files even when they did not change
    python pipeline.py --offline          use the files already in data/raw
    python pipeline.py --bucket NAME      also keep the raw files in your own AWS bucket (see cloud/)
"""
import argparse, csv, hashlib, io, logging, os, subprocess, sys, time, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import db

URL = "https://www.askebsa.dol.gov/FOIA%20Files/{year}/Latest/{name}_{year}_Latest.zip"
RAW = os.path.join(ROOT, "data", "raw")
BUILD = ["02_clean", "03_match_providers", "04_provider_history", "05_checks", "06_publish"]
log = logging.getLogger("pipeline")

# Government file -> (our table, the columns we keep). Everything loads as text first.
FILES = {
    "F_5500": ("raw.filing", """ACK_ID FORM_PLAN_YEAR_BEGIN_DATE FORM_TAX_PRD TYPE_PLAN_ENTITY_CD
        TYPE_DFE_PLAN_ENTITY_CD FINAL_FILING_IND PLAN_NAME SPONS_DFE_PN SPONSOR_DFE_NAME
        SPONS_DFE_MAIL_US_CITY SPONS_DFE_MAIL_US_STATE SPONS_DFE_EIN BUSINESS_CODE
        TOT_ACT_RTD_SEP_BENEF_CNT TYPE_PENSION_BNFT_CODE DATE_RECEIVED""".split()),
    "F_SCH_H": ("raw.finance", """ACK_ID TOT_ASSETS_EOY_AMT TOT_LIABILITIES_EOY_AMT
        NET_ASSETS_BOY_AMT NET_ASSETS_EOY_AMT TOT_INCOME_AMT TOT_EXPENSES_AMT NET_INCOME_AMT
        TOT_TRANSFERS_TO_AMT TOT_TRANSFERS_FROM_AMT""".split()),
    "F_SCH_C_PART1_ITEM2": ("raw.provider", """ACK_ID ROW_ORDER PROVIDER_OTHER_NAME
        PROVIDER_OTHER_EIN PROVIDER_OTHER_US_CITY PROVIDER_OTHER_US_STATE PROVIDER_OTHER_RELATION
        PROVIDER_OTHER_DIRECT_COMP_AMT PROV_OTHER_TOT_IND_COMP_AMT""".split()),
    "F_SCH_C_PART1_ITEM2_CODES": ("raw.provider_code", "ACK_ID ROW_ORDER SERVICE_CODE".split()),
}


def download(name, year, offline=False):
    """Fetch one file unless we already have the same size and date. Returns its path."""
    path = os.path.join(RAW, f"{name}_{year}.zip")
    if offline:
        if not os.path.exists(path):
            raise FileNotFoundError(f"{path} is missing; run without --offline")
        return path
    url = URL.format(name=name, year=year)
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=60) as r:
        size, stamp = int(r.headers["Content-Length"]), r.headers["Last-Modified"]
    note = path + ".version"
    have = ""
    if os.path.exists(note):
        with open(note) as f:
            have = f.read()
    if have == f"{size} {stamp}" and os.path.exists(path) and os.path.getsize(path) == size:
        log.info("%s %s: unchanged, not downloaded again", year, name)
        return path
    part = path + ".part"
    with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    if os.path.getsize(part) != size:
        raise IOError(f"{name} {year}: got {os.path.getsize(part)} bytes, expected {size}")
    os.replace(part, path)                 # only a complete file gets the real name
    with open(note, "w") as f:
        f.write(f"{size} {stamp}")
    log.info("%s %s: downloaded %.1f MB", year, name, size / 1e6)
    return path


def rows(path, columns):
    """Yield the chosen columns of the CSV inside a zip, with stray spaces removed."""
    with zipfile.ZipFile(path) as z:
        inside = [n for n in z.namelist() if n.lower().endswith(".csv")]
        if len(inside) != 1:
            raise ValueError(f"{path}: expected one CSV, found {inside}")
        with z.open(inside[0]) as raw:
            reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", errors="replace", newline=""))
            header = [h.strip().upper() for h in next(reader)]
            missing = [c for c in columns if c not in header]
            if missing:
                raise ValueError(f"{path}: the government removed or renamed {missing}")
            spots = [header.index(c) for c in columns]
            for r in reader:
                if len(r) != len(header):
                    raise ValueError(f"{path}: line {reader.line_num} has {len(r)} of {len(header)} fields")
                yield [" ".join(r[i].replace("\0", "").split()) for i in spots]


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def load(path, name, year, database, force=False):
    """Replace one file's rows in one transaction, so a crash can never leave half a file."""
    table, columns = FILES[name]
    digest = sha256(path)
    seen = db.psql(database, "-Atc", f"SELECT sha256 FROM etl.source_file WHERE file_name='{name}' "
                   f"AND form_year={int(year)}", capture_output=True, text=True, check=True).stdout.strip()
    if seen == digest and not force:
        log.info("%s %s: already loaded", year, name)
        return
    trimmed = path + ".csv"
    count = 0
    with open(trimmed, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        for r in rows(path, columns):
            w.writerow([year, *r])
            count += 1
    fields = ", ".join(["form_year", *(c.lower() for c in columns)])
    script = (f"BEGIN;\nDELETE FROM {table} WHERE form_year = {int(year)};\n"
              f"\\copy {table} ({fields}) FROM '{trimmed.replace(os.sep, '/')}' WITH (FORMAT csv, FORCE_NULL ({fields}))\n"
              f"INSERT INTO etl.source_file VALUES ('{name}', {int(year)}, '{digest}', {count}, now())\n"
              "ON CONFLICT (file_name, form_year) DO UPDATE SET sha256 = excluded.sha256,\n"
              "  rows_in_file = excluded.rows_in_file, loaded_at = excluded.loaded_at;\nCOMMIT;\n")
    try:
        db.psql(database, "-f", "-", input=script, text=True, encoding="utf-8", check=True)
    finally:
        os.remove(trimmed)
    log.info("%s %s: loaded %s rows", year, name, f"{count:,}")


def build(database, **kw):
    """Clean, match, check and publish. A failed check stops before the live tables change."""
    for step in BUILD:
        began = time.time()
        db.psql(database, "-f", f"sql/{step}.sql", check=True, **kw)
        log.info("%s finished in %.1f s", step, time.time() - began)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", nargs="+", type=int, default=[2023, 2024])
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--bucket", default=os.environ.get("TRACKER_BUCKET"))
    a = ap.parse_args()
    os.makedirs(RAW, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(os.path.join(ROOT, "data", "pipeline.log"), encoding="utf-8")])
    began = time.time()
    try:
        db.start()
        db.psql("plans", "-f", "sql/01_tables.sql", check=True)
        jobs = [(n, y) for y in a.years for n in FILES]
        with ThreadPoolExecutor(4) as pool:            # files do not depend on each other
            paths = list(pool.map(lambda j: download(*j, a.offline), jobs))
            if a.bucket:                               # keep the originals before we touch them
                from cloud.storage import save
                for (n, y), path in zip(jobs, paths):
                    log.info("%s %s: %s in S3", y, n, save(a.bucket, path, n, y))
            list(pool.map(lambda x: load(x[1], *x[0], "plans", a.force), zip(jobs, paths)))
        build("plans")
    except subprocess.CalledProcessError:
        log.error("Stopped: a database step failed (message above). The published tables were not changed.")
        sys.exit(1)
    except Exception as e:
        log.error("Stopped: %s. The published tables were not changed.", e)
        sys.exit(1)
    log.info("Done in %.0f s. Next: .\\step 7", time.time() - began)


if __name__ == "__main__":
    main()
