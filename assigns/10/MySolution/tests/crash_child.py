"""TEST-ONLY helper run in a subprocess: performs one case mutation and kills
itself (SIGKILL-equivalent ``os._exit``) around COMMIT.

usage: crash_child.py DB_PATH USER_ID COLLECTION_ID REVISION before|after"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from studio_db.db import Database  # noqa: E402
from studio_db.service import Service  # noqa: E402
from studio_db.sqlite_store import SqliteStore  # noqa: E402

path, user, collection, revision, when = sys.argv[1:6]
db = Database(path)
service = Service(SqliteStore(db))
hook = lambda: os._exit(9)  # noqa: E731 - no cleanup, no rollback: like kill -9
if when == "before":
    db.before_commit = hook
else:
    db.after_commit = hook
service.add_case(
    user, collection, f'"{revision}"',
    {"name": "crashy", "source": "1", "expected": {"kind": "value", "value": "1"}},
)
sys.exit(0)  # not reached
