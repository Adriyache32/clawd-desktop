# Clawd Desktop

**El copiloto de escritorio para Claude Code.** Clawd, la mascota de Claude Code, vive sobre tus ventanas y vigila todas tus sesiones: te avisa cuando Claude pide permiso o terminó, te deja aprobar sin volver a la terminal, proyecta cuándo vas a chocar con el límite de 5 horas y lanza tareas como agente independiente en su propia rama de git.

![Centro de mando](docs/screenshots/panel-overview.png)

> Clawd es un personaje de Anthropic. Este proyecto es un homenaje no oficial y no está afiliado ni respaldado por Anthropic.

## El problema

Quien usa Claude Code todo el día conoce estos dolores:

| Dolor | Qué hace Clawd |
|---|---|
| Claude espera un permiso y nadie lo ve durante 20 minutos | Burbuja sobre el escritorio y notificación con **Permitir / Siempre / Denegar**, con nivel de riesgo del comando (`rm -rf`, `push --force`, `sudo`, `curl \| sh`, `.env`...) |
| El límite de 5 horas llega por sorpresa | Anillos de uso de 5 h y semanal con **proyección**: "al ritmo actual llegas al 100% a las 10:15" |
| Varias sesiones en paralelo, no sabes cuál terminó | Vista de **Sesiones** con estado, proyecto, contexto, costo y líneas cambiadas |
| Claude se queda en un bucle de errores | Detección de **atascos**: tres fallos seguidos en 15 minutos generan una alerta |
| El contexto se llena y compacta sin aviso | Aviso al 80% y registro de cada compactación |
| Retomar una sesión vieja sale caro | Aviso del costo estimado al retomar |
| Quieres delegar una tarea y seguir con lo tuyo | **Agente**: `claude -p` en segundo plano, en una rama `clawd/...`, con tope de gasto y modos plan / editar / automático |
| Se te acabó el límite y la tarea queda a medias | Cola **"cuando se reinicie el límite"**: la tarea parte sola al reinicio |

## Capturas

| | |
|---|---|
| ![Permiso](docs/screenshots/pet-permission.png) | ![Sesiones](docs/screenshots/panel-sessions.png) |
| Clawd pide permiso por Claude, con el riesgo a la vista | Todas tus sesiones en un vistazo |
| ![Agente](docs/screenshots/panel-agent.png) | ![Actividad](docs/screenshots/panel-activity.png) |
| Tareas en segundo plano con rama, diff y costo | Línea de tiempo de todo lo que hizo Claude |
| ![Ajustes](docs/screenshots/panel-settings.png) | ![Listo](docs/screenshots/pet-done.png) |
| Umbrales, avisos y privacidad | Clawd celebra cuando Claude termina |

## Inicio rápido

```bash
git clone https://github.com/Adriyache32/clawd-desktop
cd clawd-desktop/packages/suite
./install.sh          # menú: Instalar todo
```

El instalador:

1. Instala las dependencias (GTK 3, PyGObject, pycairo) con `pacman`, `apt` o `dnf`.
2. Copia Clawd a `~/.local/share/clawd/app` y crea el comando `clawd`.
3. Si tienes Claude Code, ofrece **conectarlo** (hooks + statusline). Respalda tu `settings.json` antes de tocarlo.
4. Deja Clawd como servicio de usuario con arranque automático.
5. Opcional: Ollama para conversar con Clawd sin internet, y LobeChat.

Si ya tienes Clawd instalada:

```bash
clawd install               # conecta Claude Code (hooks + statusline)
clawd install --approvals   # además, aprueba permisos desde la burbuja
clawd status                # qué ve Clawd ahora mismo
clawd demo                  # simula una sesión sin gastar tokens
clawd --panel               # abre el Centro de mando
clawd uninstall             # desconecta y deja tu configuración como estaba
```

Reinicia tus sesiones de Claude Code después de conectar.

## Cómo funciona

```
Claude Code ──hooks──▶ clawd/bridge.py ──socket Unix 0600──▶ Clawd (mascota + Centro de mando)
            ──statusline──▶  (uso de 5 h / semanal, contexto, costo)
Clawd ──claude -p --output-format stream-json──▶ Agente en rama git propia
```

- **Hooks** de Claude Code (SessionStart, PreToolUse, PostToolUse, PostToolUseFailure, Notification, Stop, Pre/PostCompact, SessionEnd y más). Todos son asíncronos y no frenan a Claude, salvo `PermissionRequest`, que solo se instala con `--approvals` y espera tu respuesta unos segundos antes de devolver la decisión a la terminal.
- **Statusline**: Clawd muestra modelo, contexto y uso. Si ya tenías una statusline propia, la conserva y la encadena.
- **Sin Clawd abierta** los hooks terminan al instante y Claude Code sigue igual.
- Eventos nuevos (como `Interrupt`) solo se registran si tu versión de Claude Code los soporta, para que `/doctor` quede limpio.

## Centro de mando

Clic sobre Clawd abre el panel. Clic derecho abre el menú (Centro de mando, Nueva tarea, Sesiones, Silenciar 1 h, Demo, Salir).

| Sección | Qué tiene |
|---|---|
| Resumen | Límites de 5 h y semanal con proyección, trabajando / esperando, gasto, líneas cambiadas, permisos pendientes y alertas |
| Sesiones | Cada sesión con estado, proyecto, modelo, contexto, costo y última acción |
| Agente | Nueva tarea (carpeta, modo, modelo, tope en US$, rama, ahora o al reinicio), progreso en vivo, resultado, diff, repetir o continuar en la terminal |
| Actividad | Línea de tiempo de herramientas, errores, permisos y compactaciones |
| Ajustes | Conexión con Claude Code, avisos, sonidos, umbrales y privacidad |

## Agente independiente

Una tarea del agente es una sesión de Claude Code sin terminal:

- Corre `claude -p` con `--permission-mode plan|acceptEdits|auto`, `--max-budget-usd` y tu modelo.
- Si la carpeta es un repo git, crea la rama `clawd/<tarea>-<id>` para que nada toque tu rama de trabajo.
- Al terminar guarda resultado, costo y diffstat. Puedes repetirla, cancelarla o continuarla en la terminal con `claude --resume`.
- Desde el chat de la mascota: `! agrega tests para src/cart.ts`.

## Privacidad y seguridad

- **Sin telemetría.** Nada sale de tu PC: los hooks hablan con Clawd por un socket Unix con permisos 0600 en `$XDG_RUNTIME_DIR`.
- Clawd nunca aprueba nada sola. Si no respondes a tiempo, la decisión vuelve a la terminal.
- `clawd install` respalda `settings.json` y `clawd uninstall` quita solo lo que agregó Clawd.
- El agente trabaja en una rama aparte y con tope de gasto.
- El instalador web opcional escucha solo en `127.0.0.1`, exige un token por sesión y rechaza peticiones de otras webs.
- Las claves de NVIDIA y ElevenLabs se leen de archivos con permisos 600 o de variables de entorno.

## Requisitos

| Necesario | Opcional |
|---|---|
| Linux con X11 y compositor | Claude Code (para todo lo de arriba) |
| Python 3.11+ con PyGObject y pycairo, GTK 3 | `notify-send` y `canberra-gtk-play` o `pw-play` para avisos y sonidos |
| | `xprintidle`, `playerctl`, Ollama |

## La mascota

Además de vigilar a Claude, Clawd sigue siendo una mascota: se sienta a teclear cuando Claude trabaja, levanta los brazos cuando necesita tu atención, se preocupa cuando hay un atasco, celebra cuando termina, duerme cuando no usas el PC y se pone audífonos si suena música.

Escribe en la barra bajo Clawd:

| Escribes | Qué pasa |
|---|---|
| `uso`, `sesiones`, `panel`, `demo` | Resumen de límites, sesiones activas, abre el panel o simula una sesión |
| `! <tarea>` | Lanza la tarea con el agente de Claude Code (o OpenCode si no hay `claude`) |
| `abre youtube`, `abre la terminal`, `busca <tema>` | Abre apps o busca en el navegador |
| `sube el volumen`, `captura`, `bloquea`, `calla`, `habla` | Atajos del sistema |
| Cualquier pregunta | Responde el modelo local (Ollama) |

## Modelos

El instalador recomienda uno según tu RAM. Cualquier otro modelo de Ollama también sirve: elige **Otro** y escribe su nombre.

| Modelo | RAM en uso | Nivel |
|---|---|---|
| `qwen2.5:0.5b` | ~0.4 GB | ★☆☆☆☆ muy básico |
| `qwen2.5:1.5b` | ~1.0 GB | ★★☆☆☆ básico |
| `qwen3:1.7b` | ~1.4 GB | ★★☆☆☆ básico |
| `qwen2.5:3b` | ~2.0 GB | ★★★☆☆ aceptable |
| `qwen3:4b` | ~2.7 GB | ★★★☆☆ aceptable |
| `gemma3:4b` | ~3.3 GB | ★★★☆☆ multimodal |
| `llama3.1:8b` | ~4.7 GB | ★★★★☆ bueno |
| `deepseek-r1:8b` | ~5.0 GB | ★★★★☆ razona paso a paso |
| `qwen3:8b` | ~5.2 GB | ★★★★☆ de los mejores |
| `gemma3:12b` | ~8.1 GB | ★★★★★ muy capaz |
| `phi4:14b` | ~9.1 GB | ★★★★★ denso y listo |
| `qwen3:14b` | ~9.3 GB | ★★★★★ el más completo |
| `kimi-k3:cloud` | nube | ★★★★★ requiere `ollama signin` |
| `nvidia/nemotron-3-super-120b-a12b` | nube | ★★★★★ requiere clave de NVIDIA |
| `nvidia/nemotron-3-ultra-550b-a55b` | nube | ★★★★★ requiere clave de NVIDIA |

Para los modelos de NVIDIA, guarda tu clave en `~/.config/clawd/nvidia.key` (permisos 600) o define `MASCOT_NVIDIA_KEY`.

### Regulador de RAM

Antes de cada respuesta, Clawd mira la memoria libre:

| RAM libre | Qué hace |
|---|---|
| Más de 3 GB | Usa tu modelo, contexto 2048, lo libera a los 30 s |
| 1.6 a 3 GB | Baja a un modelo más chico, contexto 1024, lo libera a los 10 s |
| 0.7 a 1.6 GB | Usa el más pequeño (0.5b), contexto 512, lo libera al instante |
| Menos de 0.7 GB | No carga ningún modelo y te avisa en la burbuja |

### Consumo medido (v3, solo la mascota)

| Recurso | Consumo |
|---|---|
| RAM de la mascota | ~8 MB en reposo, ~47 MB en el pico |
| RAM del modelo | 0.4 a 4.7 GB según el modelo, solo mientras chateas |
| Disco: dependencias | ~60 a 80 MB, suelen venir instaladas |
| Disco: Ollama | 38 MB |
| Disco: modelo | 0.4 GB (`0.5b`) a 4.7 GB (`7b`) |

Medido con `ps -o rss` en reposo y con el pico que reporta systemd (`Memory peak`) tras varias horas de uso.

## Voz

| Motor | Peso | Calidad | Cómo activarlo |
|---|---|---|---|
| ElevenLabs | nube | la mejor | clave en `~/.config/clawd/eleven.key` o `MASCOT_ELEVEN_KEY` |
| Piper | ~180 MB | natural, offline | `MASCOT_TTS=piper` |
| espeak-ng | ya instalado | robótica | respaldo automático |
| Pocket-TTS | ~2 GB | muy buena, clona voz | `pip install "pocket-tts[audio]"` |

Con `MASCOT_TTS=auto` usa ElevenLabs si hay clave, si no Piper, y si no espeak-ng.

## Configuración

Todo se ajusta con variables de entorno o en `~/.config/clawd/profile.env`. Los perfiles de [`packages/normal`](packages/normal) y [`packages/optimized`](packages/optimized) traen valores listos.

| Variable | Por defecto | Para qué |
|---|---|---|
| `MASCOT_OLLAMA_MODEL` | `qwen2.5:1.5b` | Modelo que usa |
| `MASCOT_API` | `auto` | `ollama`, `nvidia` o `auto` |
| `MASCOT_OLLAMA` | `http://localhost:11434` | Dirección de Ollama |
| `MASCOT_RAM_GUARD` | `on` | Regulador de RAM |
| `MASCOT_TTS` | `auto` | `auto`, `eleven`, `piper`, `pocket`, `espeak` u `off` |
| `MASCOT_USER_NAME` | tu nombre de usuario del sistema | Cómo te llama Clawd |
| `MASCOT_BROWSER`, `MASCOT_TERMINAL`, `MASCOT_FILES` | se detectan solos | Apps que abre |
| `MASCOT_OPENCODE`, `MASCOT_AGENT_MODEL` | `opencode` del PATH | Agente para las órdenes con `!` |

## Estructura

| Ruta | Qué es |
|---|---|
| [`packages/mascot/claude-mascot.py`](packages/mascot/claude-mascot.py) | La mascota (GTK 3 + cairo) |
| [`packages/mascot/clawd/`](packages/mascot/clawd) | `core` (estado y alertas), `bridge` (hooks y statusline), `ipc`, `agent`, `panel`, `notify` |
| [`packages/mascot/tests/`](packages/mascot/tests) | Tests sin GTK, con un `claude` falso |
| [`packages/suite`](packages/suite) | Instalador de terminal, instalador web opcional y LobeChat |
| [`packages/normal`](packages/normal), [`packages/optimized`](packages/optimized) | Perfiles de configuración |

```bash
python3 -m unittest discover -s packages/mascot/tests
```

## Contribuir

Los issues y pull requests son bienvenidos. Ver [CONTRIBUTORS.md](CONTRIBUTORS.md) y [CHANGELOG.md](CHANGELOG.md). Autor y mantenedor: **Adriyache32**.

## Licencia

[MIT](LICENSE).
