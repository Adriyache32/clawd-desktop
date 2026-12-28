# @clawd/mascot

La mascota de escritorio: un solo archivo Python que dibuja a Clawd (pixel-art original de Claude Code) sobre GTK3 + cairo, sin fondo, con animaciones, voz y un cerebro local o en la nube.

## Qué es

- **`claude-mascot.py`** — la app completa (~20 KB).
- Ventana transparente always-on-top, arrastrable, con burbuja de cómic.
- Poses: `idle`, `code` (sentado tecleando), `sleep`, `music`, `happy`.
- Reacciona al cursor (acariciar/mover/soltar).
- Habla con **Ollama** (local), **NVIDIA** o **Ollama Cloud**.
- **Regulador de RAM**: adapta modelo, contexto y `keep_alive` a la memoria libre.
- Voz: **ElevenLabs** (nube, si hay clave) → **Piper** (natural, offline) → espeak-ng (respaldo).

## Requisitos

- Python 3.11+ con `python-gobject` y `python-cairo`, GTK3 y un compositor X11.
- Opcional: `xprintidle`, `playerctl`, `imagemagick`, `xdotool`, Ollama.

## Uso directo

```bash
python3 claude-mascot.py
```

Variables: `MASCOT_OLLAMA_MODEL`, `MASCOT_API=ollama|nvidia|auto`, `MASCOT_OLLAMA`,
`MASCOT_NVIDIA_KEY` (o `~/.config/clawd/nvidia.key`), `MASCOT_TTS=auto|eleven|piper|pocket|espeak|off`, `MASCOT_ELEVEN_KEY`, `MASCOT_ELEVEN_VOICE`, `MASCOT_PIPER_VOICE`, `MASCOT_USER_NAME`, `MASCOT_BROWSER`, `MASCOT_TERMINAL`, `MASCOT_FILES`, `MASCOT_OPENCODE`, `MASCOT_AGENT_MODEL`.
La tabla completa está en el [README principal](../../README.md#configuración).

La instalación y el servicio systemd los maneja el paquete **`suite`**.
