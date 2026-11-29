"""Entry point for the LAMBDA-studio database service and studio client.

Run:  python app.py [--host 127.0.0.1] [--port 8000]

Open http://127.0.0.1:8000/ for the studio. All database contents are held in
process memory and are lost when this process stops.
"""

import argparse
import logging

from studio_host import create_studio_app

app = create_studio_app()


def main() -> None:
    parser = argparse.ArgumentParser(description="LAMBDA-studio database service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    # Local development server only; threaded, no debugger or reloader.
    app.run(host=args.host, port=args.port, debug=False, threaded=True)


if __name__ == "__main__":
    main()
