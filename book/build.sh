#!/usr/bin/env bash
# Build the book: the repo's Markdown pages -> book/build/agentic-tutorial.tex -> book/out/agentic-tutorial.pdf
#
#   book/build.sh            # build the PDF
#   book/build.sh --check    # also fail on broken links, missing glyphs, undefined references
#   book/build.sh --tex-only # stop after the .tex
#
# Needs only Docker. The toolchain is pinned: pandoc 3.14 + TeX Live 2026 (book/Dockerfile) and
# mermaid-cli 12.0.1 for the diagrams. The outline is book/contents.txt.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
CHECK="" TEX_ONLY=""
for arg in "$@"; do
  case "$arg" in
    --check) CHECK="--check" ;;
    --tex-only) TEX_ONLY=1 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

IMAGE="agentic-book:$(git hash-object book/Dockerfile | cut -c1-12)"
MERMAID="minlag/mermaid-cli:12.0.1"
# Dates in the PDF come from the last commit, not from the machine's clock.
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git log -1 --format=%ct)}"
export FORCE_SOURCE_DATE=1
COMMIT="$(git rev-parse --short HEAD)$(git diff --quiet HEAD -- . 2>/dev/null || echo '+changes')"
DATE="$(date -u -d "@$SOURCE_DATE_EPOCH" +%Y-%m-%d 2>/dev/null || date -u -r "$SOURCE_DATE_EPOCH" +%Y-%m-%d)"

in_image() {  # run a command in the book image, as the current user, in the repo
  docker run --rm -u "$(id -u):$(id -g)" -v "$ROOT:/data" -w /data -e HOME=/tmp \
    -e SOURCE_DATE_EPOCH -e FORCE_SOURCE_DATE --entrypoint "$1" "$IMAGE" "${@:2}"
}

if ! docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "== building the toolchain image $IMAGE (once)"
  docker build -q -t "$IMAGE" book >/dev/null
fi

echo "== checking the excerpts match the code"
in_image python3 docs/sync_excerpts.py --check

echo "== composing the pages"
in_image python3 book/prepare.py $CHECK

echo "== rendering diagrams"
todo=()
for mmd in book/build/diagrams/*.mmd; do
  [[ -e "$mmd" && ! -e "${mmd%.mmd}.pdf" ]] && todo+=("$mmd")
done
for mmd in "${todo[@]+"${todo[@]}"}"; do
  docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$ROOT:/data" "$MERMAID" \
    -q -t neutral -i "/data/$mmd" -o "/data/${mmd%.mmd}.pdf"
done
echo "   $(ls book/build/diagrams/*.mmd 2>/dev/null | wc -l | tr -d ' ') diagrams, ${#todo[@]} rendered now"

echo "== pandoc: Markdown -> LaTeX"
in_image pandoc --defaults book/defaults.yaml -M date="$DATE, commit $COMMIT"
echo "   book/build/agentic-tutorial.tex"
[[ -n "$TEX_ONLY" ]] && exit 0

echo "== LuaLaTeX: LaTeX -> PDF"
if ! in_image latexmk -lualatex -interaction=nonstopmode -halt-on-error -quiet \
      -outdir=book/build book/build/agentic-tutorial.tex >book/build/latexmk.out 2>&1; then
  grep -A5 '^!' book/build/agentic-tutorial.log | head -30 >&2
  echo "LaTeX failed: see book/build/agentic-tutorial.log" >&2
  exit 1
fi
mkdir -p book/out
cp book/build/agentic-tutorial.pdf book/out/agentic-tutorial.pdf

LOG=book/build/agentic-tutorial.log
missing=$(grep -c 'Missing character' "$LOG" || true)
undefined=$(grep -cE 'Reference .* undefined|There were undefined references' "$LOG" || true)
pages=$(grep -oE 'Output written on .* \(([0-9]+) pages' "$LOG" | grep -oE '[0-9]+ pages' || true)
# A link to a relative path resolves next to the PDF file, where nothing is: prepare.py should
# have turned every one into an internal link or plain text.
relative=$(grep -oE '\\href\{[^}]*\}' book/build/agentic-tutorial.tex | grep -cvE '\{(https?|mailto):' || true)
echo "   book/out/agentic-tutorial.pdf: ${pages:-? pages}, $missing missing glyphs, $undefined undefined references, $relative relative links"
if [[ -n "$CHECK" && ( "$missing" != 0 || "$undefined" != 0 || "$relative" != 0 ) ]]; then
  grep -E 'Missing character|Reference .* undefined' "$LOG" | sort | uniq -c | head -20 >&2
  grep -oE '\\href\{[^}]*\}' book/build/agentic-tutorial.tex | grep -vE '\{(https?|mailto):' | sort | uniq -c | head -20 >&2
  exit 1
fi
