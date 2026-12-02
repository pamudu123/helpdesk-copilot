"""Local development Postgres (16 + pgvector) for the Case Intelligence MVP.

Stands in for Supabase Postgres when Docker is not available.

Usage (from repo root):
    uv run --project devdb python devdb/devdb.py start     # init if needed, start on port 54329
    uv run --project devdb python devdb/devdb.py stop
    uv run --project devdb python devdb/devdb.py status
    uv run --project devdb python devdb/devdb.py reset     # drop + recreate database 'app', apply migrations
    uv run --project devdb python devdb/devdb.py createdb NAME   # fresh database with migrations applied
    uv run --project devdb python devdb/devdb.py psql [NAME] [-c SQL]

Connection string: postgresql://postgres@127.0.0.1:54329/app
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pgserver  # noqa: F401  (only used to locate the bundled binaries)

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / ".data"
LOG = Path(__file__).resolve().parent / ".data.log"
PORT = int(os.environ.get("DEVDB_PORT", "54329"))
BIN = Path(pgserver.__file__).resolve().parent / "pginstall" / "bin"
MIGRATIONS = ROOT / "supabase" / "migrations"
LOCAL_BOOTSTRAP = ROOT / "supabase" / "local" / "00_supabase_compat.sql"


def exe(name: str) -> str:
    return str(BIN / (name + (".exe" if os.name == "nt" else "")))


def run(args: list[str], check: bool = True, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, check=check, text=True, **kw)


def is_running() -> bool:
    r = run([exe("pg_ctl"), "status", "-D", str(DATA)], check=False, capture_output=True)
    return r.returncode == 0


def start() -> None:
    if not (DATA / "PG_VERSION").exists():
        DATA.mkdir(parents=True, exist_ok=True)
        run([exe("initdb"), "-D", str(DATA), "-U", "postgres", "-A", "trust", "-E", "UTF8", "--locale=C"],
            capture_output=True)
    if is_running():
        print(f"devdb already running on {PORT}")
        return
    # Detach fully so the server does not hold the caller's stdout open (otherwise pipes hang).
    flags = 0x00000008 | 0x00000200 if os.name == "nt" else 0  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    run([exe("pg_ctl"), "start", "-D", str(DATA), "-l", str(LOG), "-w",
         "-o", f"-p {PORT} -c listen_addresses=127.0.0.1"],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags)
    print(f"devdb started: postgresql://postgres@127.0.0.1:{PORT}/app")
    r = psql_capture("postgres", "select 1 from pg_database where datname='app'")
    if "1" not in r:
        reset()


def stop() -> None:
    if is_running():
        run([exe("pg_ctl"), "stop", "-D", str(DATA), "-m", "fast"])
    print("devdb stopped")


def psql_capture(db: str, sql: str) -> str:
    r = run([exe("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "postgres", "-d", db,
             "-tAc", sql], capture_output=True, check=False)
    return r.stdout


def apply_file(db: str, path: Path) -> None:
    run([exe("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "postgres", "-d", db,
         "-v", "ON_ERROR_STOP=1", "-q", "-f", str(path)])


def createdb(name: str) -> None:
    run([exe("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "postgres", "-d", "postgres", "-q",
         "-c", f'drop database if exists "{name}" with (force)', "-c", f'create database "{name}"'])
    apply_file(name, LOCAL_BOOTSTRAP)
    for f in sorted(MIGRATIONS.glob("*.sql")):
        apply_file(name, f)
    print(f"database '{name}' ready: postgresql://postgres@127.0.0.1:{PORT}/{name}")


def reset() -> None:
    createdb("app")


def main() -> None:
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "start":
        start()
    elif cmd == "stop":
        stop()
    elif cmd == "status":
        print("running" if is_running() else "stopped", f"(port {PORT})")
    elif cmd == "reset":
        reset()
    elif cmd == "createdb":
        createdb(sys.argv[2])
    elif cmd == "psql":
        args = sys.argv[2:]
        db = "app"
        if args and not args[0].startswith("-"):
            db, args = args[0], args[1:]
        os.execv(exe("psql"), [exe("psql"), "-h", "127.0.0.1", "-p", str(PORT), "-U", "postgres", "-d", db, *args])
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
