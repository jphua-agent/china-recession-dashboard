#!/usr/bin/env python3
"""Entrypoint to refresh all China macro data and rebuild docs/data/dashboard_data.json."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from pipeline.build_data import run_pipeline


def main() -> int:
    run_pipeline(REPO_ROOT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
