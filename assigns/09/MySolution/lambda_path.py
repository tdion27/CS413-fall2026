"""Make the provided LAMBDA3 implementation importable.

lambda3.py imports its sibling basics0.py as a top-level module, so the
LAMBDA3 directory itself must be on sys.path. Import this module before
importing lambda3. LAMBDA3/ is the library supplied with Assign07/08.
"""

import sys
from pathlib import Path

LAMBDA3_DIR = Path(__file__).resolve().parent / "LAMBDA3"

if str(LAMBDA3_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA3_DIR))
