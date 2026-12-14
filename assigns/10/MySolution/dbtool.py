"""Database maintenance: init/migrate, integrity check, backup, restore.

    python dbtool.py init                          create or migrate the database
    python dbtool.py check                         integrity + foreign-key check
    python dbtool.py backup [--out FILE]           safe online backup (service may run)
    python dbtool.py verify FILE                   validate a backup without restoring
    python dbtool.py restore FILE --yes            validate, then replace the live DB
                                                   (stop the service first; only an active
                                                   writer is detected, an idle service is not)

The database file is STUDIO_DB_PATH (default data/studio.sqlite3); override
with --db. Backups are written *outside* the live file (default
backups/ next to the project), with owner-only permissions.

What a backup contains: accounts (including Argon2id password verifiers),
programs, collections and cases. It deliberately does NOT contain sessions or
throttle state, and never any deployment secret (STUDIO_SECRET_KEY lives only
in the environment). A restored database therefore has no live sessions:
every user signs in again.
"""

import argparse
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from settings import DEFAULT_DB_PATH
from studio_db.db import SCHEMA_VERSION, Database

REQUIRED_TABLES = {"users", "sessions", "throttle", "programs", "collections", "cases", "snapshots"}
SENSITIVE_TABLES = ("sessions", "throttle", "snapshots")  # emptied in backups


class ToolError(Exception):
    pass


def _problems(path: Path) -> list[str]:
    """Open read-only and report anything wrong; [] means healthy."""
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error as exc:
        return [f"cannot open: {exc}"]
    try:
        out = [r[0] for r in con.execute("PRAGMA integrity_check") if r[0] != "ok"]
        out += [f"foreign key violation in {r[0]}" for r in con.execute("PRAGMA foreign_key_check")]
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version > SCHEMA_VERSION:
            out.append(f"schema version {version} is newer than this application ({SCHEMA_VERSION})")
        if version < 1:
            out.append("not a LAMBDA-studio database (schema version 0)")
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        missing = REQUIRED_TABLES - tables
        if missing and version >= 1:
            out.append("missing tables: " + ", ".join(sorted(missing)))
        return out
    except sqlite3.DatabaseError as exc:
        return [f"not a readable SQLite database: {exc}"]
    finally:
        con.close()


def _private_dir(path: Path):
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)


def backup(db_path: Path, out: Path | None) -> Path:
    if not db_path.exists():
        raise ToolError(f"no database at {db_path}")
    if out is None:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        out = Path(__file__).resolve().parent / "backups" / f"studio-{stamp}.sqlite3"
    out = out.resolve()
    if out == db_path.resolve() or out.parent == db_path.resolve().parent and out.name.startswith(db_path.name):
        raise ToolError("the backup must be a different file from the live database (and its -wal/-shm)")
    if out.exists():
        raise ToolError(f"{out} already exists; choose another name")
    _private_dir(out.parent)
    fd, tmp_name = tempfile.mkstemp(dir=out.parent, prefix=".backup-", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=30)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)  # consistent snapshot even while the service writes
            finally:
                dst.close()
        finally:
            src.close()
        con = sqlite3.connect(tmp, isolation_level=None)
        try:
            for table in SENSITIVE_TABLES:  # no sessions, throttle state or cursors
                con.execute(f"DELETE FROM {table}")
            con.execute("PRAGMA journal_mode = DELETE")  # one self-contained file
            con.execute("VACUUM")  # also drops the deleted rows' bytes
        finally:
            con.close()
        problems = _problems(tmp)
        if problems:
            raise ToolError("backup failed validation: " + "; ".join(problems))
        os.chmod(tmp, 0o600)
        with open(tmp, "rb") as handle:
            os.fsync(handle.fileno())
        os.replace(tmp, out)
        return out
    finally:
        tmp.unlink(missing_ok=True)


def restore(backup_path: Path, db_path: Path) -> Path | None:
    """Validate ``backup_path`` completely, build the new database beside the
    live one, then swap it in. Returns the safety copy of the old database."""
    if not backup_path.exists():
        raise ToolError(f"no such backup: {backup_path}")
    problems = _problems(backup_path)
    if problems:
        raise ToolError("backup is not valid, live data untouched: " + "; ".join(problems))
    db_path = db_path.resolve()
    _private_dir(db_path.parent)
    fd, tmp_name = tempfile.mkstemp(dir=db_path.parent, prefix=".restore-", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    safety = None
    try:
        src = sqlite3.connect(f"file:{backup_path}?mode=ro", uri=True)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
            finally:
                dst.close()
        finally:
            src.close()
        con = sqlite3.connect(tmp, isolation_level=None)
        for table in SENSITIVE_TABLES:  # never revive sessions, even from a hand-made file
            con.execute(f"DELETE FROM {table}")
        con.close()
        Database(tmp).close()  # applies pending migrations to an older backup
        problems = _problems(tmp)
        if problems:
            raise ToolError("restored copy failed validation, live data untouched: " + "; ".join(problems))
        if db_path.exists():
            live = sqlite3.connect(db_path, timeout=2, isolation_level=None)
            try:
                live.execute("BEGIN EXCLUSIVE")  # fails if a writer is active
                live.execute("ROLLBACK")
            except sqlite3.OperationalError:
                raise ToolError("the live database is in use; stop the service first") from None
            finally:
                live.close()
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            safety = db_path.with_name(f"{db_path.name}.pre-restore-{stamp}")
            src = sqlite3.connect(db_path)
            dst = sqlite3.connect(safety)
            try:
                src.backup(dst)
            finally:
                dst.close()
                src.close()
            os.chmod(safety, 0o600)
        os.chmod(tmp, 0o600)
        for suffix in ("-wal", "-shm"):  # stale journals must not replay onto the new file
            Path(str(db_path) + suffix).unlink(missing_ok=True)
        os.replace(tmp, db_path)
        return safety
    finally:
        tmp.unlink(missing_ok=True)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--db", type=Path, default=Path(os.environ.get("STUDIO_DB_PATH") or DEFAULT_DB_PATH))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("check")
    b = sub.add_parser("backup")
    b.add_argument("--out", type=Path)
    v = sub.add_parser("verify")
    v.add_argument("file", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("file", type=Path)
    r.add_argument("--yes", action="store_true", help="confirm replacing the live database")
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            Database(args.db).close()
            print(f"database ready at {args.db} (schema {SCHEMA_VERSION})")
        elif args.command == "check":
            if not args.db.exists():
                raise ToolError(f"no database at {args.db}")
            problems = _problems(args.db)
            if problems:
                print("FAILED: " + "; ".join(problems))
                return 1
            print("ok: integrity_check and foreign_key_check passed")
        elif args.command == "backup":
            print(f"backup written to {backup(args.db, args.out)}")
        elif args.command == "verify":
            problems = _problems(args.file)
            if problems:
                print("INVALID: " + "; ".join(problems))
                return 1
            print("ok: backup is a valid LAMBDA-studio database")
        elif args.command == "restore":
            if not args.yes:
                raise ToolError("restore replaces the live database; re-run with --yes after stopping the service")
            safety = restore(args.file, args.db)
            print(f"restored {args.file} to {args.db}; sessions cleared (users must sign in again)")
            if safety:
                print(f"previous database kept at {safety}")
    except ToolError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
