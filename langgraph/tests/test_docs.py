"""The code in docs/ is copied from the lessons by ../docs/sync_excerpts.py: check it's current."""

import subprocess
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]


def test_docs_excerpts_are_up_to_date() -> None:
    sync = PROJECT.parent / "docs" / "sync_excerpts.py"
    result = subprocess.run([sys.executable, str(sync), "--check", str(PROJECT / "docs")], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr + "\nrun: python3 docs/sync_excerpts.py"
