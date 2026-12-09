"""Production helpers (lessons/production.py), and the excerpts of them in the root docs."""

import asyncio
import subprocess
import sys
from pathlib import Path

from lessons.production import PROMPT_VERSION, stamped_triage

REPO = Path(__file__).resolve().parents[2]


def test_answers_are_stamped_with_what_produced_them() -> None:
    record = asyncio.run(stamped_triage("I was charged twice for the same order!"))
    assert record["prompt_version"] == PROMPT_VERSION
    assert record["model"] == "test"  # TestModel, set in conftest.py
    assert record["input_tokens"] > 0
    assert record["triage"]["priority"] in {"urgent", "normal"}


def test_root_docs_excerpts_are_up_to_date() -> None:
    """Every code excerpt in docs/ matches the code it was copied from."""
    check = subprocess.run(
        [sys.executable, str(REPO / "docs/sync_excerpts.py"), "--check"], capture_output=True, text=True
    )
    assert check.returncode == 0, check.stdout + check.stderr
