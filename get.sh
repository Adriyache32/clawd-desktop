#!/usr/bin/env bash
# Instalación en una línea:
#   curl -fsSL https://raw.githubusercontent.com/Adriyache32/clawd-desktop/main/get.sh | bash
# Descarga Clawd en ~/.local/share/clawd/src y corre el instalador de un clic.
set -euo pipefail
REPO="https://github.com/Adriyache32/clawd-desktop"
DEST="${CLAWD_SRC:-$HOME/.local/share/clawd/src}"
echo "Clawd: descargando en $DEST…"
if command -v git >/dev/null 2>&1; then
  if [ -d "$DEST/.git" ]; then git -C "$DEST" pull --ff-only -q; else rm -rf "$DEST"; git clone -q --depth 1 "$REPO" "$DEST"; fi
else
  mkdir -p "$DEST"
  curl -fsSL "$REPO/archive/refs/heads/main.tar.gz" | tar -xz -C "$DEST" --strip-components=1
fi
if [ -t 1 ] && [ -r /dev/tty ]; then exec bash "$DEST/packages/suite/install.sh" --yes "$@" </dev/tty; fi
exec bash "$DEST/packages/suite/install.sh" --yes "$@"
