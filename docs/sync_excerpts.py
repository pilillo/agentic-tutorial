"""Keep the code in the docs identical to the code that runs.

A code block in a Markdown page is an excerpt when the line before it is a marker:

    <!-- excerpt: ../../flink-agents/python/src/log_triage/actions.py#triage_log,_count -->
    ```python
    ...
    ```

The path is relative to the page. After ``#`` come the names to copy, in order: top-level
functions, classes, assignments, or ``Class.method``. This script replaces each block with
the current source of those names.

    python3 docs/sync_excerpts.py           # rewrite the blocks
    python3 docs/sync_excerpts.py --check   # exit 1 if any block is out of date (used by tests)
    python3 docs/sync_excerpts.py --check langgraph/docs   # another folder of pages

With no folder given it scans the repository's docs/ and each project's docs/.

Standard library only, so it runs with any Python 3.9+.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

DOCS = Path(__file__).resolve().parent
MARKER = re.compile(
    r"(?P<marker><!-- excerpt: (?P<path>[^#\s]+)#(?P<names>[\w.,]+) -->\n)"
    r"```(?P<lang>\w*)\n(?P<body>.*?)```",
    re.DOTALL,
)


def _find(tree: ast.Module, name: str) -> ast.AST:
    parts = name.split(".")
    scope = tree.body
    node = None
    for part in parts:
        for candidate in scope:
            names = []
            if isinstance(candidate, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                names = [candidate.name]
            elif isinstance(candidate, ast.Assign):
                names = [t.id for t in candidate.targets if isinstance(t, ast.Name)]
            elif isinstance(candidate, ast.AnnAssign) and isinstance(candidate.target, ast.Name):
                names = [candidate.target.id]
            if part in names:
                node = candidate
                scope = getattr(candidate, "body", [])
                break
        else:
            raise KeyError(name)
    return node


def _source(path: Path, names: list[str]) -> str:
    text = path.read_text()
    tree = ast.parse(text)
    lines = text.splitlines()
    chunks = []
    for name in names:
        node = _find(tree, name)
        start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])
        chunk = lines[start - 1 : node.end_lineno]
        indent = min(len(line) - len(line.lstrip()) for line in chunk if line.strip())
        chunks.append("\n".join(line[indent:] for line in chunk))
    return "\n\n\n".join(chunks) + "\n"


DEFAULT_FOLDERS = [DOCS] + [DOCS.parent / p / "docs" for p in ("pydantic-ai", "flink-agents", "langgraph")]


def sync(check: bool, folders: list[Path]) -> int:
    stale = []
    pages = sorted(page for folder in folders if folder.is_dir() for page in folder.rglob("*.md"))
    for page in pages:
        text = page.read_text()

        def replace(match: re.Match) -> str:
            source = (page.parent / match["path"]).resolve()
            try:
                body = _source(source, match["names"].split(","))
            except (OSError, KeyError) as error:
                raise SystemExit(f"{page}: cannot excerpt {match['path']}#{match['names']}: {error}")
            return f"{match['marker']}```{match['lang']}\n{body}```"

        updated = MARKER.sub(replace, text)
        if updated != text:
            stale.append(page.relative_to(DOCS.parent))
            if not check:
                page.write_text(updated)
    if stale:
        verb = "out of date" if check else "updated"
        print(f"{verb}: " + ", ".join(str(p) for p in stale))
    return 1 if (check and stale) else 0


if __name__ == "__main__":
    folders = [Path(arg).resolve() for arg in sys.argv[1:] if not arg.startswith("--")]
    sys.exit(sync(check="--check" in sys.argv, folders=folders or DEFAULT_FOLDERS))
