"""Project-wide paths and business definitions.

Every analytical constant that is *not* a cost (costs come from the cost files)
lives here so the whole project uses one definition of "night" and "since launch".
"""
from __future__ import annotations

import logging
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
SQL_DIR = ROOT / "sql"
OUTPUT_DIR = ROOT / "outputs"
REPORT_DIR = ROOT / "reports"

# Business definitions (from questions.md)
NIGHT_START_HOUR = 0          # inclusive, IST
NIGHT_END_HOUR = 4            # exclusive, IST -> half-open [00:00, 04:00)
LAUNCH_TS_IST = "2026-09-28 00:00:00"
DATA_START_DATE = "2026-08-03"  # Monday of week 1
IST_OFFSET_MINUTES = 330      # UTC+05:30, India has no daylight saving time

# Reproducibility
RANDOM_SEED = 20260928
N_BOOTSTRAP = 2000

RAW_FILES = {
    "orders": "orders.csv",
    "customers": "customers.csv",
    "stores": "stores.csv",
    "riders": "riders.csv",
    "experiment_assignment": "experiment_assignment.csv",
    "cost_rider_by_hour": "cost_rider_by_hour.csv",
    "cost_sheet": "cost_sheet.json",
}


def get_logger(name: str) -> logging.Logger:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    return logging.getLogger(name)
