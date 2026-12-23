"""Runs the real pipeline on made-up filings, in its own database (plans_test)."""
import csv, functools, http.server, io, os, subprocess, sys, tempfile, threading, unittest, zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [ROOT, os.path.join(ROOT, "tools")]
import db, pipeline

DB = "plans_test"
ALPHA = "Alpha Recordkeeping Services, Inc."


def q(sql):
    """Run one query and return its rows as lists of text."""
    out = db.psql(DB, "--csv", "-t", "-c", sql, capture_output=True, encoding="utf-8", check=True).stdout
    return list(csv.reader(io.StringIO(out)))


def one(sql):
    return q(sql)[0][0]


def write_zip(path, header, lines):
    text = io.StringIO()
    w = csv.writer(text)
    w.writerow(header)
    w.writerows(lines)
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("file.csv", text.getvalue())


class Filings:
    """Collects made-up filings and writes them as the four government files."""
    def __init__(self):
        self.data = {(n, y): [] for n in pipeline.FILES for y in (2023, 2024)}
        self.count = 0

    def add(self, year, plan, providers, fund=None, year_end=None, retirement="2J"):
        self.count += 1
        ack = f"ACK{self.count:05}"
        year_end = year_end or f"{year}-12-31"
        self.data["F_5500", year].append([ack, f"{year}-01-01", year_end, "2", fund, "0", f"{plan} PLAN", "001",
            f"SPONSOR {plan}", "BOSTON", "MA", f"9{plan:0>8}", "541990", "150", retirement, f"{year + 1}-07-01"])
        self.data["F_SCH_H", year].append([ack, 100, 0, 90, 100, 15, 5, 10, 0, 0])
        for i, (name, ein, codes, paid) in enumerate(providers, 1):
            self.data["F_SCH_C_PART1_ITEM2", year].append([ack, i, name, ein, "BOSTON", "MA", "NONE", paid, 0])
            for c in codes.split():
                self.data["F_SCH_C_PART1_ITEM2_CODES", year].append([ack, i, c])

    def both(self, plan, before, after):
        self.add(2023, plan, [before])
        self.add(2024, plan, [after])

    def write(self, folder):
        for (name, year), lines in self.data.items():
            write_zip(os.path.join(folder, f"{name}_{year}.zip"), pipeline.FILES[name][1], lines)

    def load(self, folder):
        for name, year in self.data:
            pipeline.load(os.path.join(folder, f"{name}_{year}.zip"), name, year, DB)


def sample():
    f = Filings()
    alpha = (ALPHA, "111223333", "15 50", 1000)
    for n in range(12):
        f.both(f"10{n:02}", alpha, alpha)
    noid, typo = ("ALPHA RECORDKEEPING SERVICES", None, "64", 10), (ALPHA, "111223334", "15", 10)
    near = ("ALPHA RECORDKEEPNG SERVICES", "000000000", "15", 10)
    f.both("2001", noid, noid)
    f.both("2002", typo, typo)
    f.both("2003", near, near)
    f.both("2004", near, near)
    f.both("3001", alpha, ("Beta Benefits LLC", "222334444", "15", 10))                    # a real switch
    f.both("3002", ("Gamma Pension Group", None, "15", 10), ("Gamma Partners", None, "15", 10))  # maybe a rename
    f.both("3003", ("FIDELITY INVESTMENTS INSTITUTIONAL", "333445555", "64", -40),
           ("FIDELITY WORKPLACE SERVICES LLC", "333446666", "15", 10))                     # one firm, two names
    f.both("3004", alpha, ("Lawful LLP", "444556666", "29", 10))                           # names no recordkeeper
    f.add(2023, "3005", [alpha])                                                           # never files again
    for n in range(12):                                                                    # a merger
        f.both(f"40{n:02}", ("Delta Trust", "555667777", "15", 10), ("Epsilon Trust", "666778888", "15", 10))
    f.add(2024, "5001", [alpha], fund="M", retirement=None)                                # a fund, not a plan
    f.add(2024, "6001", [("Beta Benefits LLC", "222334444", "15", 10)], year_end="2024-06-30")
    f.add(2024, "6001", [alpha])                                                           # later period wins
    f.add(2023, "7001", [(n, None, "29", 1) for n in ("Schwabe, Williamson & Wyatt", "Valicenti Advisory Services",
          "Sentinel Pension, LLC", "Nationwide Planning Associates")]
          + [(n, None, "15", 1) for n in ("Charles Schwab & Co., Inc.", "VALIC", "Sentinel Benefits Group, Inc.",
                                          "Nationwide", "American Trust Company")])
    f.add(2024, "7001", [(None, None, "15", 1)])                                           # no name, no ID
    return f


class Database(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.start()
        db.ensure_database(DB)
        db.psql(DB, "-c", "DROP SCHEMA IF EXISTS raw, etl, next, dw CASCADE", check=True)
        db.psql(DB, "-f", "sql/01_tables.sql", check=True)
        cls.folder = tempfile.TemporaryDirectory()
        cls.filings = sample()
        cls.filings.write(cls.folder.name)
        cls.filings.load(cls.folder.name)
        pipeline.build(DB, stdout=subprocess.DEVNULL)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def provider(self, plan, year=2023):
        return q(f"SELECT p.provider_key, pp.matched_by FROM dw.provider_payment pp JOIN dw.provider p USING "
                 f"(provider_id) WHERE plan_id = '9{plan:0>8}-001' AND form_year = {year}")[0]

    def result(self, plan):
        found = q(f"SELECT result FROM dw.recordkeeper_change WHERE plan_id = '9{plan:0>8}-001'")
        return found[0][0] if found else None

    def group(self, name):
        return one(f"SELECT provider_group FROM dw.provider WHERE display_name = '{name}'")

    def test_names_are_cleaned(self):
        for messy, clean in {"The Sentinel Benefits Group, L.L.C.": "SENTINEL BENEFITS GROUP",
                             "Smith & Co.": "SMITH", "A.B.C.  Trust Co": "ABC TRUST", "Inc.": "INC"}.items():
            self.assertEqual(one(f"SELECT public.name_key('{messy}')"), clean)

    def test_missing_id_is_filled_from_the_exact_name(self):
        self.assertEqual(self.provider("2001"), ["111223333", "name"])

    def test_mistyped_id_is_corrected(self):
        self.assertEqual(self.provider("2002"), ["111223333", "mistyped id"])

    def test_near_match_is_only_put_on_the_review_list(self):
        self.assertEqual(self.provider("2003"), ["NAME:ALPHA RECORDKEEPNG SERVICES", "name only"])
        self.assertEqual(q("SELECT unmatched_name, its_tax_id FROM dw.review_list"),
                         [["ALPHA RECORDKEEPNG SERVICES", "111223333"]])

    def test_row_without_name_or_id_is_unknown(self):
        self.assertEqual(self.provider("7001", 2024), ["UNKNOWN", "unknown"])

    def test_families_do_not_swallow_lookalikes(self):
        for name, group in {"Charles Schwab & Co., Inc.": "Schwab", "VALIC": "Corebridge (VALIC)",
                            "Sentinel Benefits Group, Inc.": "Sentinel Group (MA)", "Nationwide": "Nationwide",
                            "American Trust Company": "American Trust"}.items():
            self.assertEqual(self.group(name), group)
        for name in ("Schwabe, Williamson & Wyatt", "Valicenti Advisory Services", "Sentinel Pension, LLC",
                     "Nationwide Planning Associates"):
            self.assertEqual(self.group(name), one(f"SELECT public.name_key('{name}')"))

    def test_changes_between_years(self):
        for plan, expected in {"1000": "stayed", "2001": "stayed", "3001": "switched", "3002": "possible rename",
                               "3003": "stayed", "3004": None, "3005": None, "4000": "switched"}.items():
            self.assertEqual(self.result(plan), expected, plan)

    def test_merger_is_not_counted_as_switching(self):
        self.assertEqual(q("SELECT from_group, to_group, plans FROM dw.mass_move"), [["DELTA TRUST", "EPSILON TRUST", "12"]])
        self.assertEqual(q("SELECT plan_id FROM dw.true_switch"), [["900003001-001"]])

    def test_scorecard(self):
        # Alpha's comparable plans: twelve "10xx" plans, 2001, 2002 and 3001. Plan 3004 is the unclear one.
        self.assertEqual(q("SELECT plans_before, won, lost, net, unclear FROM dw.provider_scorecard "
                           "WHERE provider_group = 'ALPHA RECORDKEEPING SERVICES'"), [["15", "0", "1", "-1", "1"]])
        self.assertEqual(q("SELECT won, lost FROM dw.provider_scorecard WHERE provider_group = 'BETA BENEFITS'"),
                         [["1", "0"]])

    def test_funds_stay_out_and_the_later_filing_wins(self):
        self.assertEqual(one("SELECT count(*) FROM dw.filing WHERE plan_id = '900005001-001'"), "0")
        self.assertEqual(q("SELECT year_end FROM dw.filing WHERE plan_id = '900006001-001'"), [["2024-12-31"]])

    def test_running_again_changes_nothing(self):
        snapshot = ("SELECT (SELECT count(*) FROM raw.provider), (SELECT max(loaded_at) FROM etl.source_file), "
                    "(SELECT md5(string_agg(s::text, '|' ORDER BY s::text)) FROM dw.provider_scorecard s), "
                    "(SELECT md5(string_agg(p::text, '|' ORDER BY p::text)) FROM dw.provider_payment p)")
        before = q(snapshot)
        self.filings.load(self.folder.name)
        pipeline.build(DB, stdout=subprocess.DEVNULL)
        self.assertEqual(q(snapshot), before)

    def test_failed_check_keeps_the_published_tables(self):
        before = q("SELECT count(*), sum(direct_paid) FROM dw.provider_payment")
        db.psql(DB, "-c", "INSERT INTO raw.provider (form_year, ack_id, row_order) VALUES (2024, 'NOBODY', '1')", check=True)
        try:
            with self.assertRaises(subprocess.CalledProcessError):
                pipeline.build(DB, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.assertEqual(q("SELECT count(*), sum(direct_paid) FROM dw.provider_payment"), before)
            self.assertEqual(q("SELECT DISTINCT check_name FROM etl.check_result WHERE severity = 'stop' AND NOT passed ORDER BY 1"),
                             [["every file loaded completely"], ["every provider row belongs to a filing"]])
        finally:
            db.psql(DB, "-c", "DELETE FROM raw.provider WHERE ack_id = 'NOBODY'", check=True)

    def test_corrected_file_replaces_the_old_rows(self):
        name, columns = "F_SCH_C_PART1_ITEM2", pipeline.FILES["F_SCH_C_PART1_ITEM2"][1]
        lines = [list(r) for r in self.filings.data[name, 2023]]
        rows = "SELECT count(*), sum(provider_other_direct_comp_amt::numeric) FROM raw.provider WHERE form_year = 2023"
        before = q(rows)[0]
        lines[0][7] += 5
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "new.zip")
            write_zip(path, columns, lines)
            pipeline.load(path, name, 2023, DB)
            self.assertEqual(q(rows)[0], [before[0], str(int(before[1]) + 5)])
            write_zip(path, columns, lines[:3] + [["cut off"]])                 # a damaged file
            with self.assertRaises(ValueError):
                pipeline.load(path, name, 2023, DB)
            self.assertEqual(q(rows)[0], [before[0], str(int(before[1]) + 5)])   # still the last good one
        pipeline.load(os.path.join(self.folder.name, f"{name}_2023.zip"), name, 2023, DB)
        self.assertEqual(q(rows)[0], before)


class Files(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "f.zip")

    def test_reads_only_wanted_columns_and_trims(self):
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("f.csv", '\ufeffA,B,C\r\n1," two  words ",3\r\n')
        self.assertEqual(list(pipeline.rows(self.path, ["C", "B"])), [["3", "two words"]])

    def test_missing_column_stops(self):
        write_zip(self.path, ["A"], [[1]])
        with self.assertRaisesRegex(ValueError, "removed or renamed"):
            list(pipeline.rows(self.path, ["A", "B"]))

    def test_download_skips_unchanged_and_refetches_changed(self):
        site, raw = os.path.join(self.tmp.name, "site"), os.path.join(self.tmp.name, "raw")
        os.mkdir(site); os.mkdir(raw)
        gets = []

        class Handler(http.server.SimpleHTTPRequestHandler):
            def do_GET(self):
                gets.append(self.path)
                super().do_GET()

            def log_message(self, *a):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=site))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        old = pipeline.URL, pipeline.RAW
        pipeline.URL, pipeline.RAW = f"http://127.0.0.1:{server.server_port}/{{name}}_{{year}}.zip", raw
        try:
            with open(os.path.join(site, "X_2024.zip"), "wb") as f:
                f.write(b"one")
            pipeline.download("X", 2024)
            pipeline.download("X", 2024)
            self.assertEqual(len(gets), 1)
            with open(os.path.join(site, "X_2024.zip"), "wb") as f:
                f.write(b"three")
            path = pipeline.download("X", 2024)
            self.assertEqual(len(gets), 2)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"three")
        finally:
            pipeline.URL, pipeline.RAW = old
            server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
