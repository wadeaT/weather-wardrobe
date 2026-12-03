"""Local entrypoint.

Lets you run `uvicorn app:app` from the repo root. This file re-exports the
app defined in backend/main.py (which Vercel runs directly, with Root Directory = backend).
"""

import sys
from pathlib import Path

# backend/ modules import each other by plain name (e.g. `from interpret import ...`).
sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from main import app  # noqa: E402,F401
