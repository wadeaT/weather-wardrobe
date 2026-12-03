"""Vercel entrypoint.

Vercel looks for a FastAPI `app` in a root-level file such as app.py, so this file re-exports the
app defined in backend/main.py. Locally you can keep running `uvicorn main:app` from backend/.
"""

import sys
from pathlib import Path

# backend/ modules import each other by plain name (e.g. `from interpret import ...`).
sys.path.insert(0, str(Path(__file__).resolve().parent / "backend"))

from main import app  # noqa: E402,F401
