"""Finds or starts the project's PostgreSQL.

On this PC it uses the portable copy in tools/pgsql (only reachable from this computer).
If PGHOST is set (for example on GitHub), it uses that server and starts nothing.
"""
import os, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = os.path.join(ROOT, "tools", "pgsql", "bin")
DATA = os.path.join(ROOT, "data", "db")
LOCAL = "PGHOST" not in os.environ
HIDDEN = (0x08000000 | 0x00000200) if os.name == "nt" else 0   # no extra windows
if LOCAL:
    os.environ.update(PGHOST="localhost", PGPORT="5435", PGUSER="plans")
os.environ.setdefault("PGCLIENTENCODING", "UTF8")
os.environ.setdefault("PGOPTIONS", "-c client_min_messages=warning")


def tool(name, *args, **kw):
    exe = os.path.join(BIN, name + ".exe") if LOCAL else name
    return subprocess.run([exe, *args], cwd=ROOT, creationflags=HIDDEN, **kw)


def psql(db, *args, **kw):
    return tool("psql", "-d", db, "-X", "-q", "-v", "ON_ERROR_STOP=1", *args, **kw)


def running():
    return tool("pg_isready", stdout=subprocess.DEVNULL).returncode == 0


def ensure_database(name):
    found = psql("postgres", "-Atc", f"SELECT 1 FROM pg_database WHERE datname = '{name}'",
                 capture_output=True, text=True)
    if found.stdout.strip() != "1":
        tool("createdb", name, check=True)


def start():
    if LOCAL and not running():
        quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not os.path.exists(os.path.join(DATA, "PG_VERSION")):
            tool("initdb", "-D", DATA, "-U", "plans", "-A", "trust", "-E", "UTF8", "--locale=C",
                 "--locale-provider=builtin", "--builtin-locale=C.UTF-8", check=True, **quiet)
        tool("pg_ctl", "-D", DATA, "-l", os.path.join(ROOT, "data", "db.log"), "-w",
             "-o", "-p 5435 -c listen_addresses=localhost -c work_mem=64MB -c shared_buffers=256MB "
                   "-c max_wal_size=2GB", "start", **quiet)
    for _ in range(30):
        if running():
            break
        time.sleep(1)
    else:
        sys.exit("The database did not start. Look in data/db.log.")
    ensure_database("plans")


def stop():
    if LOCAL:
        tool("pg_ctl", "-D", DATA, "-m", "fast", "-w", "stop", stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    if sys.argv[1:] == ["stop"]:
        stop(); print("Database stopped.")
    else:
        start(); print("Database is running.")
