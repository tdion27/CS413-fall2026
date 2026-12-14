"""Process settings read from the environment (no secrets in code)."""

import os
from dataclasses import dataclass
from pathlib import Path

from auth.config import AuthConfig

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "data" / "studio.sqlite3"


@dataclass(frozen=True)
class Settings:
    db_path: Path
    auth: AuthConfig

    @classmethod
    def from_env(cls, env=None, *, host="127.0.0.1", port=8000):
        env = os.environ if env is None else env
        defaults = [f"http://127.0.0.1:{port}", f"http://localhost:{port}"]
        return cls(
            db_path=Path(env.get("STUDIO_DB_PATH") or DEFAULT_DB_PATH),
            auth=AuthConfig.from_env(env, default_origins=defaults),
        )
