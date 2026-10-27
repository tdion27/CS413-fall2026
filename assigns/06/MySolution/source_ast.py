"""Access to the supplied Assignment 5 source AST without modifying it."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path


_SOURCE_PATH = Path(__file__).resolve().parents[2] / "05" / "lambda1_vp.py"
_SPEC = importlib.util.spec_from_file_location("assignment5_lambda1_vp", _SOURCE_PATH)
if _SPEC is None or _SPEC.loader is None:
    raise ImportError(f"cannot load supplied source AST: {_SOURCE_PATH}")

_MODULE = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MODULE
_SPEC.loader.exec_module(_MODULE)

for _name in dir(_MODULE):
    if not _name.startswith("_"):
        globals()[_name] = getattr(_MODULE, _name)
