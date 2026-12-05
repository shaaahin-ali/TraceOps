"""
Local Postgres for development (no Docker needed)
===================================================
Runs the Postgres + pgvector build bundled with the `pgserver` pip package on a
FIXED port, with data in backend/data/pgdata.

    py -3.11 scripts/local_db.py start    # start (creates the cluster on first run)
    py -3.11 scripts/local_db.py stop
    py -3.11 scripts/local_db.py status

Connection string:
    postgresql+asyncpg://postgres@127.0.0.1:55432/postgres
"""

import subprocess
import sys
from pathlib import Path

import pgserver

PORT = 55432
DATA = Path(__file__).resolve().parent.parent / "data" / "pgdata"
BIN = Path(pgserver.__file__).parent / "pginstall" / "bin"
EXT = ".exe" if sys.platform == "win32" else ""
URL = f"postgresql+asyncpg://postgres@127.0.0.1:{PORT}/postgres"


def _run(exe: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([str(BIN / (exe + EXT)), *args], capture_output=True, text=True)


def running() -> bool:
    return _run("pg_ctl", "-D", str(DATA), "status").returncode == 0


def start() -> None:
    if not (DATA / "PG_VERSION").exists():
        DATA.mkdir(parents=True, exist_ok=True)
        r = _run("initdb", "-D", str(DATA), "-U", "postgres", "-A", "trust")
        if r.returncode:
            sys.exit(r.stderr)
    if running():
        print(f"already running -> {URL}")
        return
    # DEVNULL, not pipes: the server process inherits them and would keep us waiting forever
    r = subprocess.run([str(BIN / ("pg_ctl" + EXT)), "-D", str(DATA), "-w", "-l", str(DATA / "log"),
                        "-o", f"-p {PORT} -h 127.0.0.1", "start"],
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if r.returncode:
        sys.exit(f"pg_ctl failed; see {DATA / 'log'}")
    print(f"started -> {URL}")


def stop() -> None:
    r = _run("pg_ctl", "-D", str(DATA), "-m", "fast", "stop")
    print((r.stdout or r.stderr).strip())


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"start": start, "stop": stop, "status": lambda: print("running" if running() else "stopped")}[cmd]()
