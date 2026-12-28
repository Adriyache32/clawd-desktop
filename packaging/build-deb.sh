#!/usr/bin/env bash
# Construye un .deb reproducible de Clawd Desktop sin depender de dpkg-deb.
# Uso: packaging/build-deb.sh
# Salida: packaging/dist/clawd_<version>_all.deb (+ .sha256)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(python3 - "$ROOT" <<'PY'
import sys
root = sys.argv[1]
sys.path.insert(0, root + "/packages/mascot")
from clawd import __version__
print(__version__)
PY
)"
EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$ROOT" log -1 --format=%ct 2>/dev/null || echo 0)}"
OUT="$ROOT/packaging/dist"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
umask 022

PKG="$STAGE/clawd_${VERSION}_all"
mkdir -p "$PKG/DEBIAN" \
         "$PKG/usr/lib/clawd/clawd" \
         "$PKG/usr/lib/clawd/skills" \
         "$PKG/usr/bin" \
         "$PKG/usr/share/applications" \
         "$PKG/usr/share/pixmaps" \
         "$PKG/usr/share/doc/clawd"

# Código, sin __pycache__ ni tests
install -m 0644 "$ROOT/packages/mascot/claude-mascot.py" "$PKG/usr/lib/clawd/claude-mascot.py"
find "$ROOT/packages/mascot/clawd" -maxdepth 1 -type f -name '*.py' -exec install -m 0644 {} "$PKG/usr/lib/clawd/clawd/" \;
cp -r "$ROOT/packages/mascot/skills/." "$PKG/usr/lib/clawd/skills/"
find "$PKG/usr/lib/clawd" -type d -name '__pycache__' -prune -exec rm -rf {} +

cat > "$PKG/usr/bin/clawd" <<'SH'
#!/bin/sh
exec python3 /usr/lib/clawd/claude-mascot.py "$@"
SH
chmod 0755 "$PKG/usr/bin/clawd"

cat > "$PKG/usr/share/applications/clawd.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=Clawd
Comment=Copiloto de escritorio para agentes de código
Exec=clawd
Icon=clawd
Terminal=false
Categories=Development;Utility;
DESKTOP

install -m 0644 "$ROOT/packages/mascot/clawd-official.png" "$PKG/usr/share/pixmaps/clawd.png"
for doc in README.md LICENSE NOTICE CHANGELOG.md; do
  install -m 0644 "$ROOT/$doc" "$PKG/usr/share/doc/clawd/$doc"
done
cat > "$PKG/usr/share/doc/clawd/copyright" <<EOF
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: clawd-desktop
Source: https://github.com/Adriyache32/clawd-desktop
Comment: Code is MIT; the Clawd character belongs to Anthropic. See NOTICE.
EOF

INSTALLED_SIZE="$(du -sk "$PKG" | cut -f1)"
cat > "$PKG/DEBIAN/control" <<EOF
Package: clawd
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.11), python3-gi, python3-cairo, gir1.2-gtk-3.0
Recommends: xprintidle, playerctl, xdotool, imagemagick, libnotify-bin, ollama
Maintainer: Adriyache32 <266348710+Adriyache32@users.noreply.github.com>
Installed-Size: ${INSTALLED_SIZE}
Description: Desktop copilot for coding agents
 Clawd watches Claude Code sessions, shows permission prompts with risk levels,
 blocks dangerous commands, projects usage limits, manages MCP servers, plugins
 and skills for Claude Code, OpenCode and Codex, and selects a local coder
 model that fits available RAM.
EOF

(cd "$PKG" && find . -type f ! -path './DEBIAN/*' -printf '%P\0' | LC_ALL=C sort -z | xargs -0 md5sum > DEBIAN/md5sums)

mkdir -p "$OUT"
cd "$STAGE"
tar --sort=name --mtime="@${EPOCH}" --owner=0 --group=0 --numeric-owner \
    --format=gnu -C "$PKG/DEBIAN" -cf - . | gzip -n -9 > control.tar.gz
tar --sort=name --mtime="@${EPOCH}" --owner=0 --group=0 --numeric-owner \
    --format=gnu -C "$PKG" --exclude='./DEBIAN' -cf - . | gzip -n -9 > data.tar.gz
printf '2.0\n' > debian-binary
rm -f "$OUT/clawd_${VERSION}_all.deb"
ar rcD "$OUT/clawd_${VERSION}_all.deb" debian-binary control.tar.gz data.tar.gz
(cd "$OUT" && sha256sum "clawd_${VERSION}_all.deb" > "clawd_${VERSION}_all.deb.sha256")
echo "Paquete: $OUT/clawd_${VERSION}_all.deb"
sha256sum "$OUT/clawd_${VERSION}_all.deb"
