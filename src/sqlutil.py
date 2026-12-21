"""Tiny loader for named SQL blocks.

SQL files are split into blocks that start with a line ``-- name: <block_name>``.
This keeps every metric in a plain .sql file that a judge can read and run,
while Python only orchestrates.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

import duckdb
import pandas as pd

from src.config import SQL_DIR

_NAME_RE = re.compile(r"^--\s*name:\s*(\S+)\s*$", re.MULTILINE)


@lru_cache(maxsize=None)
def load_blocks(relpath: str) -> dict[str, str]:
    """Return {block_name: sql_text} for one file under sql/."""
    text = (SQL_DIR / relpath).read_text(encoding="utf-8")
    parts = _NAME_RE.split(text)
    # parts = [preamble, name1, body1, name2, body2, ...]
    blocks = {}
    for i in range(1, len(parts), 2):
        body = parts[i + 1].strip().rstrip(";").strip()
        if body:
            blocks[parts[i]] = body
    if not blocks:
        raise ValueError(f"No '-- name:' blocks found in {relpath}")
    return blocks


def run_file(con: duckdb.DuckDBPyConnection, relpath: str) -> list[str]:
    """Execute every block of a DDL file in order. Returns executed block names."""
    names = []
    for name, sql in load_blocks(relpath).items():
        con.execute(sql)
        names.append(name)
    return names


def query(con: duckdb.DuckDBPyConnection, relpath: str, name: str, params: dict | None = None) -> pd.DataFrame:
    """Run one named SELECT block and return a DataFrame."""
    sql = load_blocks(relpath)[name]
    return con.execute(sql, params or {}).df()


def sql_text(relpath: str, name: str) -> str:
    return load_blocks(relpath)[name]


def answer_sql(qnum: int) -> Path:
    matches = sorted((SQL_DIR / "answers").glob(f"q{qnum:02d}_*.sql"))
    if len(matches) != 1:
        raise FileNotFoundError(f"Expected exactly one SQL file for Q{qnum}, found {matches}")
    return matches[0]
