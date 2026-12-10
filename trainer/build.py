"""Build trainer/index.html from the question bank in trainer/questions/.

    python3 trainer/build.py          # validate the bank and write index.html
    python3 trainer/build.py --check  # validate, and fail if index.html is out of date

Every question points at the chapter and section it comes from (`path#anchor`, relative to the
repository root). The build fails if the file or the heading doesn't exist, so a renamed section
can't leave a dead link in the trainer.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TEMPLATE = HERE / "template.html"
OUTPUT = HERE / "index.html"
MARKER = "/*BANK*/null"
MAX_LONGEST_SHARE = 0.30

# Topic order follows the book: Part I, the three frameworks, production, evaluation, Part VI.
ORDER = [
    "loop", "context", "when", "control", "multi", "deploy", "state",
    "pai", "lg", "flink", "mem", "sec", "change", "ops", "eval", "land",
]

PREFIX = {
    "pydantic-ai/": "PydanticAI",
    "langgraph/": "LangGraph",
    "flink-agents/": "Flink Agents",
    "docs/production/": "Production",
    "docs/evaluation/": "Evaluating agents",
}


def heading_text(line: str) -> str:
    text = line.lstrip("#").strip()
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # links → their text
    return text.replace("`", "").replace("**", "")


def slug(text: str) -> str:
    """GitHub's heading anchor: lower case, punctuation dropped, spaces to hyphens."""
    text = text.lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def headings(path: Path) -> tuple[str, dict[str, str]]:
    """The file's title (first H1) and its anchors → heading text, skipping code blocks."""
    title, anchors, seen, fenced = "", {}, {}, False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            fenced = not fenced
            continue
        if fenced or not re.match(r"#{1,6} ", line):
            continue
        text = heading_text(line)
        if not title and line.startswith("# "):
            title = text
        base = slug(text)
        n = seen.get(base, 0)
        seen[base] = n + 1
        anchors[base if n == 0 else f"{base}-{n}"] = text
    return title, anchors


def chapter_title(path: str, title: str) -> str:
    for prefix, name in PREFIX.items():
        if path.startswith(prefix):
            return f"{name} · {title}"
    return title


def load() -> tuple[dict, list[str]]:
    errors: list[str] = []
    files = {json.loads(p.read_text(encoding="utf-8"))["id"]: p for p in sorted((HERE / "questions").glob("*.json"))}
    if sorted(files) != sorted(ORDER):
        errors.append(f"topic ids {sorted(files)} don't match ORDER {sorted(ORDER)}")
    cache: dict[str, tuple[str, dict[str, str]]] = {}
    topics, questions, seen_q = [], [], set()
    for tid in ORDER:
        if tid not in files:
            continue
        data = json.loads(files[tid].read_text(encoding="utf-8"))
        where = files[tid].name
        if not data.get("name") or not data.get("sheet"):
            errors.append(f"{where}: needs a name and a sheet")
        refs: list[str] = []
        for i, item in enumerate(data["questions"], 1):
            at = f"{where} question {i}"
            if len(item) != 4:
                errors.append(f"{at}: expected [question, options, explanation, ref]")
                continue
            q, options, explanation, ref = item
            if q in seen_q:
                errors.append(f"{at}: duplicate question")
            seen_q.add(q)
            if len(options) != 4 or len(set(options)) != 4 or not all(o.strip() for o in options):
                errors.append(f"{at}: needs 4 distinct, non-empty options (the first is correct)")
            if not explanation.strip():
                errors.append(f"{at}: empty explanation")
            path, _, anchor = ref.partition("#")
            file = ROOT / path
            if not file.is_file():
                errors.append(f"{at}: {path} doesn't exist")
                continue
            if path not in cache:
                cache[path] = headings(file)
            title, anchors = cache[path]
            if anchor and anchor not in anchors:
                errors.append(f"{at}: no heading #{anchor} in {path}")
                continue
            section = anchors.get(anchor, "")
            questions.append({
                "t": tid, "q": q, "o": options, "e": explanation,
                "r": ref, "c": chapter_title(path, title), "s": "" if section == title else section,
            })
            if path not in refs:
                refs.append(path)
        topics.append({
            "id": tid, "name": data["name"], "sheet": data["sheet"],
            "read": [{"r": p, "c": chapter_title(p, cache[p][0])} for p in refs],
        })
    # Test-wise guessing: if the right answer is usually the longest option, the quiz teaches that
    # instead of the material. Chance is about 25%; fail well before "always pick the longest" pays.
    longest = sum(len(q["o"][0]) > max(len(o) for o in q["o"][1:]) for q in questions)
    if questions and longest / len(questions) > MAX_LONGEST_SHARE:
        errors.append(
            f"the correct option is the longest in {longest} of {len(questions)} questions "
            f"(over {MAX_LONGEST_SHARE:.0%}): shorten answers or lengthen distractors"
        )
    return {"topics": topics, "questions": questions}, errors


def render(bank: dict) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(MARKER) != 1:
        raise SystemExit(f"{TEMPLATE.name} must contain {MARKER} exactly once")
    data = json.dumps(bank, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return template.replace(MARKER, data)


def main() -> int:
    bank, errors = load()
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    html = render(bank)
    n = len(bank["questions"])
    if "--check" in sys.argv:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != html:
            print("trainer/index.html is out of date: run python3 trainer/build.py", file=sys.stderr)
            return 1
        print(f"trainer OK: {n} questions in {len(bank['topics'])} topics, index.html up to date")
        return 0
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"wrote {OUTPUT.relative_to(ROOT)}: {n} questions in {len(bank['topics'])} topics")
    return 0


if __name__ == "__main__":
    sys.exit(main())
