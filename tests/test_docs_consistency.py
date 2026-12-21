"""Guards against hand-typed numbers in README drifting from the generated outputs."""
import json
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"


@pytest.fixture(scope="module")
def readme():
    if not (OUT / "answer_table.csv").exists():
        pytest.skip("run python -m src.pipeline first")
    return (ROOT / "README.md").read_text()


def test_readme_answers_match_answer_table(readme):
    at = pd.read_csv(OUT / "answer_table.csv").set_index("q")
    for q, needle in [(1, "316,981"), (3, "16.89%"), (8, "85.72%"), (10, "3,702"), (11, "102,224")]:
        assert at.loc[q, "answer"].replace("%", "") in needle.replace("%", "") or needle in at.loc[q, "answer"]
        assert f"**{needle}**" in readme
    assert "−₹21.52" in at.loc[6, "answer"] and "−₹21.52" in readme
    assert "Hyderabad (−₹52.14)" in at.loc[7, "answer"] and "Hyderabad (−₹52.14)" in readme


def test_readme_data_quality_counts(readme):
    dq = pd.read_csv(OUT / "data_quality_summary.csv").set_index("issue").rows_affected_raw
    for issue in ["Duplicate order rows", "Timestamps stamped in UTC", "City spelling variants"]:
        assert f"{int(dq[issue]):,}" in readme, issue


def test_readme_experiment_numbers(readme):
    s = json.loads((OUT / "experiment_summary.json").read_text())
    assert f"{s['primary']['lift']:.2%}" in readme
    assert f"from {s['novelty']['early_lift']:.0%} to {s['novelty']['late_lift']:.0%}" in readme
    assert f"₹{s['economics']['fee_forgone_per_incremental_order']:.0f} in" in readme
