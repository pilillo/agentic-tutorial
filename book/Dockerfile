# The book's toolchain: pandoc + TeX Live (LuaLaTeX) + fonts + python3 for prepare.py.
# Pinned by tag; build.sh tags the result with a hash of this file, so it is rebuilt only
# when this file changes.
FROM pandoc/latex:3.14.0.0-ubuntu

# Fonts: DejaVu has the box-drawing characters used in code and text diagrams;
# Noto fills in symbols (✔ ✗ ★ ...) that the main fonts lack.
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends python3 fonts-dejavu-core fonts-noto-core \
 && rm -rf /var/lib/apt/lists/*

# TeX packages the base image lacks:
#   fvextra (+ lineno): line wrapping in code blocks; libertinus-fonts: the body font.
#   titlesec: chapter, section and part headings.
# TeX Live 2026 is the current release, so tlmgr installs from the live CTAN repository, which
# refuses to install until tlmgr is as new as the repository's: hence `update --self` first.
# Once TeX Live 2026 is frozen, pin it to the historic archive:
#   tlmgr option repository https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/2026/tlnet-final
RUN tlmgr update --self \
 && tlmgr install fvextra lineno libertinus-fonts titlesec \
 && luaotfload-tool --update

# Font caches must be writable by the non-root user the build runs as.
ENV TEXMFVAR=/tmp/texmf-var
