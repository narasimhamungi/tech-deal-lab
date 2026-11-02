"""Paths and settings (environment and .env)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(override=True)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = Path(os.environ.get("TECHDEAL_CONFIG_DIR", PROJECT_ROOT / "config"))
CACHE_DIR = Path(os.environ.get("TECHDEAL_CACHE_DIR", PROJECT_ROOT / "data" / "raw"))
SNAPSHOT_DIR = Path(os.environ.get("TECHDEAL_SNAPSHOT_DIR", PROJECT_ROOT / "snapshot"))
OUTPUT_DIR = Path(os.environ.get("TECHDEAL_OUTPUT_DIR", PROJECT_ROOT / "outputs"))

# SEC fair-access policy: an identifying User-Agent ("Name email") is required.
SEC_USER_AGENT = os.environ.get("TECHDEAL_SEC_USER_AGENT", "")
TIINGO_API_KEY = os.environ.get("MDL_TIINGO_API_KEY", "")
