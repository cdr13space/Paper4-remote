#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEX_FILE="${1:-main.tex}"

cd "$ROOT_DIR"

if [[ ! -f "$TEX_FILE" ]]; then
  echo "TeX file not found: $TEX_FILE" >&2
  exit 1
fi

run_tectonic() {
  local tectonic_bin="$1"
  local cache_dir="${TECTONIC_CACHE_DIR:-/tmp/tectonic-cache}"
  local config_dir="${TECTONIC_CONFIG_DIR:-/tmp/tectonic-config}"
  local home_dir="${TECTONIC_HOME_DIR:-/tmp}"

  mkdir -p "$cache_dir" "$config_dir" "$home_dir"
  XDG_CACHE_HOME="$cache_dir" XDG_CONFIG_HOME="$config_dir" HOME="$home_dir" "$tectonic_bin" "$TEX_FILE"
}

if command -v tectonic >/dev/null 2>&1; then
  run_tectonic "$(command -v tectonic)"
elif [[ -x /tmp/texenv/bin/tectonic ]]; then
  run_tectonic "/tmp/texenv/bin/tectonic"
elif command -v pdflatex >/dev/null 2>&1; then
  pdflatex -interaction=nonstopmode -halt-on-error "$TEX_FILE"
  pdflatex -interaction=nonstopmode -halt-on-error "$TEX_FILE"
elif command -v xelatex >/dev/null 2>&1; then
  xelatex -interaction=nonstopmode -halt-on-error "$TEX_FILE"
  xelatex -interaction=nonstopmode -halt-on-error "$TEX_FILE"
elif command -v lualatex >/dev/null 2>&1; then
  lualatex -interaction=nonstopmode -halt-on-error "$TEX_FILE"
  lualatex -interaction=nonstopmode -halt-on-error "$TEX_FILE"
else
  cat >&2 <<'EOF'
No TeX compiler was found.

Recommended setup:
  conda create -y -p /tmp/texenv -c conda-forge tectonic

Then build with:
  ./build_pdf.sh
EOF
  exit 1
fi

echo "Built ${TEX_FILE%.tex}.pdf"
