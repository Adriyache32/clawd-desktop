#!/usr/bin/env bash
# Clawd - instalador de la mascota de escritorio de Claude Code
set -uo pipefail

APP_NAME="Clawd"
SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
MASCOT_SRC="$SRC_DIR/../mascot"
BIN_DIR="$HOME/.local/bin"
APP_DIR="$HOME/.local/share/clawd/app"
APP="$APP_DIR/claude-mascot.py"
LAUNCHER="$BIN_DIR/clawd"
UNIT_DIR="$HOME/.config/systemd/user"
AUTOSTART_DIR="$HOME/.config/autostart"
UNIT="$UNIT_DIR/claude-mascot.service"
GUM=0; command -v gum >/dev/null 2>&1 && GUM=1
WT=0; command -v whiptail >/dev/null 2>&1 && WT=1

# ---------- UI ----------
title() {
  if [ "$GUM" = 1 ]; then
    gum style --foreground 209 --border rounded --padding "0 2" --margin "1 2" \
      --bold "$1"
  else echo "=== $1 ==="; fi
}
info() {
  if [ "$GUM" = 1 ]; then gum style --foreground 250 --margin "0 2" "$1"
  else echo "$1"; fi
}
menu() { # menu "header" item...
  local header="$1"; shift
  if [ "$GUM" = 1 ]; then
    gum choose --header "$header" --cursor "➜ " --cursor.foreground 209 --selected.foreground 209 "$@"
  elif [ "$WT" = 1 ]; then
    local args=(); local i=1
    for o in "$@"; do args+=("$i" "$o"); i=$((i+1)); done
    whiptail --title "$header" --menu "" 18 76 8 "${args[@]}" 3>&1 1>&2 2>&3
  else
    select o in "$@"; do echo "$o"; break; done
  fi
}
confirm() {
  if [ "$GUM" = 1 ]; then gum confirm --affirmative "Sí" --negative "No" "$1"
  elif [ "$WT" = 1 ]; then whiptail --yesno "$1" 12 70
  else read -rp "$1 [s/N] " a; [[ "$a" =~ ^[sS] ]]; fi
}
ask() {
  if [ "$GUM" = 1 ]; then gum input --placeholder "$2" --prompt "➜ " <<<"${2:-}"
  elif [ "$WT" = 1 ]; then whiptail --inputbox "$1" 10 70 "$2" 3>&1 1>&2 2>&3
  else read -rp "$1 " a; echo "$a"; fi
}
spin() { # spin "title" cmd...
  local t="$1"; shift
  if [ "$GUM" = 1 ]; then gum spin --spinner dot --title "$t" -- "$@"
  else echo "$t"; "$@"; fi
}
pause_ok() { [ "$GUM" = 1 ] && gum style --foreground 209 "✔ $1" || echo "OK: $1"; }

# ---------- sistema ----------
detect_pm() { for c in pacman apt dnf zypper; do command -v "$c" >/dev/null 2>&1 && echo "$c" && return; done; }
pkg_names() {
  case "$(detect_pm)" in
    pacman) echo "python-gobject python-cairo gtk3 xorg-xprintidle playerctl imagemagick xdotool libnotify" ;;
    apt)    echo "python3-gi python3-cairo gir1.2-gtk-3.0 xprintidle playerctl imagemagick xdotool libnotify-bin" ;;
    dnf)    echo "python3-gobject python3-cairo gtk3 xprintidle playerctl ImageMagick xdotool libnotify" ;;
    *)      echo "" ;;
  esac
}
have_deps() { python3 -c "import gi,cairo" >/dev/null 2>&1; }
install_deps() {
  local pm; pm=$(detect_pm); [ -z "$pm" ] && { info "Instala a mano: python-gobject, python-cairo, gtk3, xprintidle, playerctl, imagemagick."; return 1; }
  [ "${AUTO:-0}" = 1 ] || confirm "Instalo las dependencias con $pm?" || return 1
  local pkgs; pkgs=$(pkg_names)
  case "$pm" in
    pacman) spin "Instalando dependencias…" sudo pacman -S --needed --noconfirm $pkgs ;;
    apt)    spin "Instalando dependencias…" sudo apt-get install -y $pkgs ;;
    dnf)    spin "Instalando dependencias…" sudo dnf install -y $pkgs ;;
  esac
}
have_ollama() { command -v ollama >/dev/null 2>&1; }
install_ollama() {
  confirm "Ollama no está. ¿Lo instalo (script oficial)?" || return 1
  spin "Instalando Ollama…" sh -c 'curl -fsSL https://ollama.com/install.sh | sh'
  systemctl --user enable --now ollama 2>/dev/null || (nohup ollama serve >/dev/null 2>&1 &)
}
ram_gb() { awk '/MemTotal/{printf "%.1f", $2/1048576}' /proc/meminfo; }
recommend() {
  local r; r=$(ram_gb)
  awk -v r="$r" 'BEGIN{ if(r<6)print "0.5b"; else if(r<12)print "1.5b"; else if(r<20)print "3b"; else print "7b" }'
}
model_id() { case "$1" in 0.5b) echo qwen2.5:0.5b;; 1.5b) echo qwen2.5:1.5b;; 2b) echo qwen2.5:3b;; 3b) echo gemma3:4b;; 4b) echo qwen2.5:7b;; esac; }

MODELS=(
  "qwen2.5:0.5b · ~0.4 GB · mínimo"
  "qwen2.5:1.5b · ~1.0 GB · equilibrado"
  "qwen3:1.7b   · ~1.4 GB · nuevo y liviano"
  "qwen2.5:3b   · ~2.0 GB · buena calidad"
  "qwen3:4b     · ~2.7 GB · moderno"
  "gemma3:4b    · ~3.3 GB · multimodal"
  "llama3.1:8b  · ~4.7 GB · generalista"
  "deepseek-r1:8b · ~5.0 GB · razona"
  "qwen3:8b     · ~5.2 GB · de los mejores"
  "gemma3:12b   · ~8.1 GB · muy capaz"
  "phi4:14b     · ~9.1 GB · denso y listo"
  "qwen3:14b    · ~9.3 GB · el más completo"
  "kimi-k3:cloud · nube · Kimi K3 (requiere cuenta Ollama)"
  "nvidia/nemotron-3-ultra-550b-a55b · nube · Nemotron 3 Ultra (NVIDIA)"
  "nvidia/nemotron-3-super-120b-a12b · nube · Nemotron 3 Super (NVIDIA)"
  "deepseek-ai/deepseek-v4.1-flash · nube · DeepSeek V4.1 Flash (NVIDIA)"
  "z-ai/glm-5.3 · nube · GLM-5.3 (NVIDIA)"
  "z-ai/glm-5.3-flash · nube · GLM-5.3 Flash (NVIDIA)"
  "moonshotai/kimi-k3 · nube · Kimi K3 (NVIDIA)"
  "openai/gpt-oss-20b · nube · GPT-OSS 20B (NVIDIA)"
  "google/gemma-4-31b-it · nube · Gemma 4 31B (NVIDIA)"
  "meta/llama-3.2-90b-vision-instruct · nube · Llama 3.2 90B Vision (NVIDIA)"
  "mistralai/mistral-large-2-instruct · nube · Mistral Large 2 (NVIDIA)"
  "nvidia/nemotron-3.5-lightning-30b-a3b · nube · Nemotron 3.5 Lightning (NVIDIA)"
  "writer/palmyra-creative-122b · nube · Palmyra Creative (NVIDIA)"
  "Otro · escribir el nombre"
)

choose_model() {
  local rec; rec=$(recommend)
  title "Modelo del cerebro"
  info "RAM de tu PC: $(ram_gb) GB   ·   recomendado: $rec"
  local pick
  pick=$(menu "Elige el modelo (tamaño · RAM · calidad):" "${MODELS[@]}") || return
  local id
  if [[ "$pick" == Otro* ]]; then
    id=$(ask "Nombre del modelo en Ollama (ej: qwen3:8b):" "qwen2.5:1.5b")
  else
    id="${pick%% *}"   # el id es lo que va antes del primer espacio
  fi
  [ -z "$id" ] && return
  if ! [[ "$id" =~ ^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$ ]]; then info "Nombre de modelo no válido: $id"; return; fi
  local api="ollama"; [[ "$id" == *"/"* ]] && api="nvidia"
  if [ "$api" = "nvidia" ]; then info "Modelo de nube: no se descarga, se usa con tu clave de NVIDIA."; save_model "$id" "$api"; return; fi
  have_ollama || { info "Necesitas Ollama para descargar modelos."; return; }
  spin "Descargando $id…" ollama pull "$id" && {
    save_model "$id" "$api"; pause_ok "Modelo $id listo."; }
}

save_model() {
  mkdir -p "$HOME/.config/clawd"
  printf 'MASCOT_OLLAMA_MODEL=%s\nMASCOT_API=%s\n' "$1" "${2:-ollama}" > "$HOME/.config/clawd/profile.env"
  systemctl --user restart claude-mascot.service 2>/dev/null || true
}

install_files() {
  mkdir -p "$BIN_DIR" "$UNIT_DIR" "$AUTOSTART_DIR" "$APP_DIR"
  rm -rf "$APP_DIR/clawd"
  cp -r "$MASCOT_SRC/clawd" "$APP_DIR/"
  rm -rf "$APP_DIR/skills"; [ -d "$MASCOT_SRC/skills" ] && cp -r "$MASCOT_SRC/skills" "$APP_DIR/"
  find "$APP_DIR" -name __pycache__ -prune -exec rm -rf {} +
  install -m 755 "$MASCOT_SRC/claude-mascot.py" "$APP"
  [ -f "$MASCOT_SRC/clawd-official.png" ] && install -m 644 "$MASCOT_SRC/clawd-official.png" "$APP_DIR/"
  rm -f "$BIN_DIR/claude-mascot.py"   # versión antigua (un solo archivo)
  cat > "$LAUNCHER" <<EOF
#!/bin/sh
# clawd            abre la mascota (clawd --panel abre el Centro de mando)
# clawd install    conecta Clawd con Claude Code · clawd uninstall · clawd status · clawd demo
exec /usr/bin/python3 "$APP" "\$@"
EOF
  chmod 755 "$LAUNCHER"
  local model; model=$(model_id "$(recommend)")
  cat > "$UNIT" <<EOF
[Unit]
Description=Clawd - mascota de escritorio de Claude Code
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart=/usr/bin/python3 $APP
EnvironmentFile=-%h/.config/clawd/profile.env
PassEnvironment=DISPLAY XAUTHORITY
Restart=on-failure
RestartSec=3

[Install]
WantedBy=default.target
EOF
  mkdir -p "$HOME/.config/clawd"
  [ -f "$HOME/.config/clawd/profile.env" ] || cat > "$HOME/.config/clawd/profile.env" <<EOF
MASCOT_OLLAMA_MODEL=$model
MASCOT_API=auto
EOF
  cat > "$AUTOSTART_DIR/claude-mascot.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Clawd
Comment=Mascota de escritorio de Claude Code
Exec=sh -c 'systemctl --user import-environment DISPLAY XAUTHORITY; systemctl --user start claude-mascot.service || /usr/bin/python3 "$APP"'
Terminal=false
Categories=Utility;
EOF
  mkdir -p "$HOME/.local/share/applications"
  cat > "$HOME/.local/share/applications/clawd-panel.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Clawd · Centro de mando
Comment=Sesiones, límites de uso y agente de Claude Code
Exec=/usr/bin/python3 "$APP" --panel
Icon=$APP_DIR/clawd-official.png
Terminal=false
Categories=Development;Utility;
EOF
  systemctl --user daemon-reload
  systemctl --user enable claude-mascot.service >/dev/null 2>&1 || true
}

container_engine() { for c in podman docker; do command -v "$c" >/dev/null 2>&1 && echo "$c" && return; done; }

install_lobechat() {
  local eng; eng=$(container_engine)
  [ -z "$eng" ] && { info "Necesitas podman o docker para LobeChat."; return 1; }
  confirm "Instalar y arrancar LobeChat (interfaz de chat, offline con Ollama)?" || return 1
  $eng rm -f lobe-chat >/dev/null 2>&1 || true
  spin "Descargando y arrancando LobeChat…" \
    $eng run -d --name lobe-chat --network host \
    -e OLLAMA_PROXY_URL=http://127.0.0.1:11434 \
    -e OPENAI_API_KEY=sk-none \
    docker.io/lobehub/lobe-chat:latest
  sleep 3
  if $eng ps --format '{{.Names}}' 2>/dev/null | grep -q lobe-chat; then
    pause_ok "LobeChat en http://localhost:3210 (usa tus modelos locales)"
    confirm "Abrir LobeChat en el navegador?" && (xdg-open http://localhost:3210 >/dev/null 2>&1 &)
  else
    info "No arrancó. Revisa: $eng logs lobe-chat"
  fi
}

start_app() {
  systemctl --user import-environment DISPLAY XAUTHORITY 2>/dev/null || true
  systemctl --user restart claude-mascot.service >/dev/null 2>&1 || true
  sleep 1
  if systemctl --user is-active claude-mascot.service >/dev/null 2>&1; then
    pause_ok "Clawd está corriendo. Clic: Centro de mando · clic derecho: menú."
  elif [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    (nohup /usr/bin/python3 "$APP" >/dev/null 2>&1 &)
    pause_ok "Clawd está corriendo (sin systemd). Clic: Centro de mando · clic derecho: menú."
  else
    info "No hay sesión gráfica en esta terminal. Abre Clawd desde tu escritorio con: clawd"
  fi
}

connect_claude() {
  if ! command -v claude >/dev/null 2>&1; then
    info "No encontré Claude Code (comando claude). Cuando lo instales ejecuta: clawd install"
    return 0
  fi
  confirm "¿Conectar Clawd con Claude Code? (hooks + statusline; respalda tu settings.json)" || return 0
  local flags=""
  confirm "¿Aprobar permisos de Claude desde la burbuja de Clawd?" && flags="--approvals"
  /usr/bin/python3 "$APP" install $flags
}

do_install() {
  have_deps || install_deps || { info "Sin dependencias no puedo seguir."; return; }
  if confirm "¿Instalar también Ollama para conversar con Clawd sin internet? (opcional)"; then
    have_ollama || install_ollama
  fi
  install_files
  have_ollama && choose_model
  connect_claude
  start_app
}

show_status() {
  local ram; ram=$(ram_gb); local ol="no"; have_ollama && ol="sí"
  local svc; svc=$(systemctl --user is-active claude-mascot.service 2>/dev/null || echo apagada)
  title "Estado"
  info "$(printf 'RAM total : %s GB\nOllama    : %s\nServicio  : %s\nApp       : %s\nModelo    : %s' \
        "$ram" "$ol" "$svc" "$([ -f "$APP" ] && echo instalada || echo 'no instalada')" "$(recommend) (recomendado)")"
}

do_uninstall() {
  confirm "¿Desinstalar Clawd? (no borra los modelos de Ollama)" || return
  [ -f "$APP" ] && /usr/bin/python3 "$APP" uninstall >/dev/null 2>&1 || true
  systemctl --user disable --now claude-mascot.service >/dev/null 2>&1 || true
  rm -f "$UNIT" "$AUTOSTART_DIR/claude-mascot.desktop" "$LAUNCHER" "$BIN_DIR/claude-mascot.py" \
        "$HOME/.local/share/applications/clawd-panel.desktop"
  rm -rf "$APP_DIR"
  systemctl --user daemon-reload
  pause_ok "Desinstalado."
}

# ---------- un clic ----------
quick_install() {
  title "Clawd · copiloto de escritorio para Claude Code"
  info "Instalo Clawd, la conecto con Claude Code, activo el Guardián, elijo el mejor modelo gratis"
  info "para tu equipo e instalo skills y plugins esenciales. Puedes deshacerlo con: ./install.sh --uninstall"
  if [ "${YES:-0}" != 1 ]; then
    if [ -t 0 ]; then read -rp "¿Instalar todo? [S/n] " a; else a="s"; fi
    [[ -z "$a" || "$a" =~ ^[sSyY] ]] || { info "Cancelado. Usa ./install.sh --menu para elegir paso a paso."; return 0; }
  fi
  AUTO=1
  have_deps || install_deps || { info "Faltan dependencias de GTK para Python. Instálalas y vuelve a correr ./install.sh"; return 1; }
  info "Copiando archivos…"; install_files
  pause_ok "Archivos en $APP_DIR (lanzador: $LAUNCHER)"
  /usr/bin/python3 "$APP" setup --auto --plugins
  start_app
  have_ollama || info "Opcional: instala Ollama (https://ollama.com) para un cerebro privado y sin internet. Clawd te sugiere el modelo según tu RAM en Modelos."
  info "Siguiente: clic en Clawd para abrir el Centro de mando. La primera vez se abre el tutorial."
}

main() {
  case "${1:-}" in
    --menu) shift ;;
    --uninstall) do_uninstall; return ;;
    -y|--yes) YES=1 quick_install; return ;;
    -h|--help) echo "Uso: ./install.sh [--yes] [--menu] [--uninstall]"; return ;;
    *) quick_install; return ;;
  esac
  while true; do
    title "Clawd · mascota de escritorio de Claude Code"
    local choice
    choice=$(menu "¿Qué quieres hacer?" \
      "Instalar todo (Clawd + Ollama + LobeChat)" \
      "Instalar Clawd (consola)" \
      "Conectar con Claude Code" \
      "Instalar LobeChat" \
      "Instalador web (requiere navegador)" \
      "Elegir modelo" \
      "Comprobar dependencias" \
      "Ver estado" \
      "Desinstalar" \
      "Salir") || exit 0
    case "$choice" in
      "Instalar todo"*) do_install; have_ollama && install_lobechat ;;
      "Instalar Clawd"*) do_install ;;
      "Conectar"*) connect_claude ;;
      "Instalar LobeChat"*) install_lobechat ;;
      "Instalador web"*) python3 "$SRC_DIR/webui.py" ;;
      Elegir*)    choose_model ;;
      Comprobar*) have_deps && pause_ok "Dependencias OK." || install_deps ;;
      Ver*)       show_status ;;
      Desinstalar*) do_uninstall ;;
      *) exit 0 ;;
    esac
    [ "$GUM" = 1 ] && gum confirm --affirmative "Volver al menú" --negative "Salir" "" || true
    [ $? -ne 0 ] && exit 0
  done
}

main "$@"
