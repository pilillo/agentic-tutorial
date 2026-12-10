"""Compose the repo's Markdown pages into one book source, following book/contents.txt.

    python3 book/prepare.py [--check]

Writes book/build/book.md and one book/build/diagrams/<sha>.mmd per Mermaid diagram.
The pages stay the only source of the content; this script only:

- strips front matter, and gives every heading an id unique across the book
  (<page-id>--<github-slug>), so links between pages keep working inside the PDF
- rewrites links: to a page in the book, to a lesson listing in the appendix, to the web;
  anything else (a data file, a folder, a page left out) becomes text plus its repo path
- turns ```mermaid blocks into images rendered by build.sh, and <br> in table cells into "; "
- adds parts (# Title), appendices (## Title) and full source listings (source: path)

With --check it exits 1 if a link points nowhere; pages under a docs/ folder that the
outline leaves out are listed as a warning.
"""

from __future__ import annotations

import hashlib
import posixpath
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOK = ROOT / "book"
BUILD = BOOK / "build"
DIAGRAMS = BUILD / "diagrams"

FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})(.*)$")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LINK = re.compile(r"(?<!!)\[((?:[^\[\]]|\[[^\]]*\])*)\]\(([^)\s]+)\)")
# "**Next:** [...]" and "**Back to:** [...]" lines, which point to the next page on the web.
NAVIGATION = re.compile(r"^\*\*(Next|Back to|Previous):\*\*")
# A link (its text may contain inline code), or inline code outside a link: group 2 is set only
# for a link.
LINK_OR_CODE = re.compile(r"(?<!!)\[((?:`[^`]*`|[^\[\]`]|\[[^\]]*\])*)\]\(([^)\s]+)\)|`[^`]*`")
LANGUAGES = {".py": "python", ".java": "java", ".yaml": "yaml", ".yml": "yaml", ".sh": "bash", ".json": "json"}
REPO_URL = "https://github.com/pilillo/agentic-tutorial"
# Pages the book leaves out, and the chapter a link to them goes to instead.
README_IN_BOOK = {"README.md": "book/chapters/introduction.md",
                  "pydantic-ai/docs/00-quickstart.md": "docs/getting-started.md",
                  "pydantic-ai/README.md": "pydantic-ai/docs/index.md",
                  "langgraph/README.md": "langgraph/docs/index.md"}
REPLACEMENTS = {"📖": "(read)"}
# Wording written for the web that reads wrong in print. Applied to prose only, never to code.
IN_PRINT = [
    (re.compile(r"\b([Tt])his page\b"), r"\1his chapter"),
    (re.compile(r"\b([Tt])hese pages\b"), r"\1hese chapters"),
    (re.compile(r"\b([Tt])his (?:repository|repo)\b"), r"\1his book"),
    (re.compile(r"\bthe project README\b"), "the project's setup chapter"),
]


def in_print(line: str) -> str:
    for pattern, replacement in IN_PRINT:
        line = pattern.sub(replacement, line)
    return line


def path_id(path: str) -> str:
    """A repo path as an id: pydantic-ai/docs/01-hello-agent.md -> pydantic-ai-docs-01-hello-agent."""
    return re.sub(r"[^a-z0-9]+", "-", path.lower().removesuffix(".md")).strip("-")


def github_slug(text: str) -> str:
    """The anchor GitHub gives a heading, which is what the pages' #links were written for."""
    text = LINK.sub(r"\1", text)
    text = re.sub(r"[`*]", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def outside_code(lines: list[str]):
    """Yield (index, line, in_code) for each line, tracking fenced code blocks."""
    fence = None
    for i, line in enumerate(lines):
        m = FENCE.match(line)
        if fence is None and m:
            fence = m.group(2)
            yield i, line, True
        elif fence is not None:
            if m and m.group(2).startswith(fence[0] * len(fence)) and not m.group(3).strip():
                fence = None
            yield i, line, True
        else:
            yield i, line, False


class Book:
    def __init__(self, outline: Path):
        self.items: list[tuple[str, str]] = []  # (kind, value): part, appendix, page, source
        for raw in outline.read_text().splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("## "):
                self.items.append(("appendix", line[3:].strip()))
            elif line.startswith("# "):
                self.items.append(("part", line[2:].strip()))
            elif line.startswith("source:"):
                self.items.append(("source", line.removeprefix("source:").strip()))
            else:
                self.items.append(("page", line))
        missing = [v for k, v in self.items if k in ("page", "source") and not (ROOT / v).is_file()]
        if missing:
            sys.exit("contents.txt names files that do not exist:\n  " + "\n  ".join(missing))
        self.pages = [v for k, v in self.items if k == "page"]
        self.sources = {v for k, v in self.items if k == "source"}
        self.anchors = {p: self._anchors(p) for p in self.pages}
        self.problems: list[str] = []

    def _anchors(self, page: str) -> dict[str, str]:
        """github slug -> book id, for every heading of a page (the H1 is the page id)."""
        pid, seen, anchors = path_id(page), {}, {}
        lines = (ROOT / page).read_text().splitlines()
        for _, line, code in outside_code(lines):
            m = None if code else HEADING.match(line)
            if not m:
                continue
            slug = github_slug(m.group(2))
            n = seen.get(slug, 0)
            seen[slug] = n + 1
            slug = f"{slug}-{n}" if n else slug
            anchors[slug] = pid if len(m.group(1)) == 1 and pid not in anchors.values() else f"{pid}--{slug}"
        return anchors

    # ---- links -------------------------------------------------------------------------
    def link(self, page: str, text: str, target: str) -> str:
        if re.match(r"^[a-z]+:", target):
            return f"[{text}]({target})"
        path, _, anchor = target.partition("#")
        repo_path = posixpath.normpath(posixpath.join(posixpath.dirname(page), path)) if path else page
        if repo_path in self.anchors:
            anchors = self.anchors[repo_path]
            if not anchor:
                return f"[{text}](#{path_id(repo_path)})"
            if anchor in anchors:
                return f"[{text}](#{anchors[anchor]})"
            self.problems.append(f"{page}: no heading '#{anchor}' in {repo_path}")
            return f"[{text}](#{path_id(repo_path)})"
        if repo_path in self.sources:
            return f"[{text}](#src-{path_id(repo_path)})"
        alias = README_IN_BOOK.get(repo_path)  # a page the book leaves out: the chapter that replaces it
        if alias in self.anchors:
            return f"[{text}](#{path_id(alias)})"
        if not (ROOT / repo_path).exists():
            self.problems.append(f"{page}: link to {target} -> {repo_path} does not exist")
        if repo_path.endswith(".md") and repo_path != "README.md" and "/data/" not in repo_path:  # data: printed as a path
            self.problems.append(f"{page}: links to {repo_path}, which the book leaves out")
        if (ROOT / repo_path).exists() and not repo_path.endswith(".md"):  # code and data: one click to GitHub
            kind = "tree" if (ROOT / repo_path).is_dir() else "blob"
            return f"[{text}]({REPO_URL}/{kind}/main/{repo_path.rstrip('/')})"
        name = posixpath.basename(repo_path.rstrip("/"))
        return text if name and name in text else f"{text} (`{repo_path}`)"

    def rewrite_links(self, page: str, line: str) -> str:
        """Rewrite links, and leave inline code alone. Whole links are matched first, so a link
        whose text is code ([`lessons/l03_tools.py`](...)) is rewritten too."""
        def one(m: re.Match) -> str:
            return self.link(page, m.group(1), m.group(2)) if m.group(2) else m.group(0)
        return LINK_OR_CODE.sub(one, line)

    # ---- pages -------------------------------------------------------------------------
    def page(self, page: str, demote: int) -> str:
        text = (ROOT / page).read_text()
        if text.startswith("---\n"):
            text = text.split("\n---\n", 1)[1]
        for old, new in REPLACEMENTS.items():
            text = text.replace(old, new)
        lines = text.splitlines()
        out: list[str] = []
        anchors = iter(self.anchors[page].values())
        unnumbered = " .unnumbered" if page.startswith("book/chapters/") else ""
        diagram: list[str] | None = None
        for _, line, code in outside_code(lines):
            if diagram is not None:  # inside a ```mermaid block
                if FENCE.match(line):
                    out.append(self.diagram("\n".join(diagram)))
                    diagram = None
                else:
                    diagram.append(line)
                continue
            if code:
                m = FENCE.match(line)
                if m and m.group(3).strip() == "mermaid":
                    diagram = []
                    continue
                out.append(line)
                continue
            if NAVIGATION.match(line):  # web navigation: the book's order replaces it
                continue
            m = HEADING.match(line)
            if m:
                level = min(len(m.group(1)) + demote, 6)
                # the book numbers sections itself: drop numbers written into the heading
                title = self.rewrite_links(page, re.sub(r"^\d+\.(\d+\.?)*\s+(?=[A-Z\"(])", "", m.group(2)))
                out.append(f"{'#' * level} {title} {{#{next(anchors)}{unnumbered}}}")
                continue
            if line.lstrip().startswith("|"):
                line = re.sub(r"<br\s*/?>", "; ", line)
            out.append(self.rewrite_links(page, in_print(line)))
        return "\n".join(out)

    def diagram(self, source: str) -> str:
        sha = hashlib.sha256(source.encode()).hexdigest()[:16]
        (DIAGRAMS / f"{sha}.mmd").write_text(source + "\n")
        return f"\n![](book/build/diagrams/{sha}.pdf)\n"

    def source(self, path: str) -> str:
        text = (ROOT / path).read_text().rstrip("\n")
        longest = max((len(m) for m in re.findall(r"`{3,}", text)), default=2)
        fence = "`" * max(3, longest + 1)
        lang = LANGUAGES.get(Path(path).suffix, "")
        return f"## `{path}` {{#src-{path_id(path)}}}\n\n{fence}{lang}\n{text}\n{fence}"

    def compose(self) -> str:
        blocks: list[str] = []
        in_appendix = False
        for kind, value in self.items:
            if kind == "part":
                blocks.append(f"```{{=latex}}\n\\part{{{value}}}\n```")
            elif kind == "appendix":
                if not in_appendix:
                    blocks.append("```{=latex}\n\\appendix\n```")
                    in_appendix = True
                blocks.append(f"# {value} {{#appendix-{path_id(value)}}}")
            elif kind == "page":
                blocks.append(self.page(value, demote=1 if in_appendix else 0))
            else:
                blocks.append(self.source(value))
        return "\n\n".join(blocks) + "\n"

    def left_out(self) -> list[str]:
        docs = [p.relative_to(ROOT).as_posix() for p in ROOT.glob("**/docs/**/*.md") if ".venv" not in p.parts]
        return sorted(set(docs) - set(self.pages))


def main() -> int:
    check = "--check" in sys.argv
    DIAGRAMS.mkdir(parents=True, exist_ok=True)
    for old in DIAGRAMS.glob("*.mmd"):
        old.unlink()
    book = Book(BOOK / "contents.txt")
    (BUILD / "book.md").write_text(book.compose())
    print(f"prepare: {len(book.pages)} pages, {len(book.sources)} listings, "
          f"{len(list(DIAGRAMS.glob('*.mmd')))} diagrams -> book/build/book.md")
    for page in book.left_out():
        print(f"  warning: {page} is not in book/contents.txt")
    for problem in book.problems:
        print(f"  {'error' if check else 'warning'}: {problem}")
    return 1 if check and book.problems else 0


if __name__ == "__main__":
    sys.exit(main())
