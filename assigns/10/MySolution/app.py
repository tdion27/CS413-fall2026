"""Entry point for the password-authenticated LAMBDA-studio.

Run:  python app.py [--host 127.0.0.1] [--port 8000]

Open http://127.0.0.1:8000/ for the studio. Data is stored in the SQLite file
named by STUDIO_DB_PATH (default: data/studio.sqlite3).
"""

import argparse
import logging

from settings import Settings
from studio_db.db import Database
from studio_host import create_studio_app


def build_app(settings: Settings):
    return create_studio_app(Database(settings.db_path), settings.auth)


def main() -> None:
    parser = argparse.ArgumentParser(description="LAMBDA-studio (authenticated)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    app = build_app(Settings.from_env(host=args.host, port=args.port))
    # Local development server only; threaded, no debugger or reloader.
    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
