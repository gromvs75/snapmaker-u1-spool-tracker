#!/usr/bin/env python3
"""Run Tracker 2.1.1 from source, using the existing 2.1 profile."""
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
    from tracker_app import main
    raise SystemExit(main())
