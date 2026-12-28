# Clawd Desktop

**Tu copiloto de escritorio para programar con IA.** Clawd vive sobre tus ventanas y vigila tus sesiones de Claude Code: te avisa cuando pide permiso o termina, bloquea lo catastrófico, proyecta tus límites, lanza tareas en su propia rama y te ayuda con modelos y extensiones. También detecta OpenCode y Codex y les instala MCP, skills y plugins.

```bash
curl -fsSL https://raw.githubusercontent.com/Adriyache32/clawd-desktop/main/get.sh | bash
```

Un comando deja Claude Code conectado, Guardián activo, un modelo gratuito adecuado a tu equipo, skills en español y plugins esenciales. Después, un tutorial de 2 minutos. Para programar en local: `clawd models --coder`. Paquete `.deb` reproducible en [`packaging/`](packaging/README.md).

![Centro de mando](docs/screenshots/panel-overview.png)

> Clawd es un personaje de Anthropic. Este proyecto es un homenaje no oficial y no está afiliado ni respaldado por Anthropic. Licencia del código: MIT; el personaje no está cubierto ([NOTICE](NOTICE)).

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
| Modo automático y miedo a un `rm -rf ~` | **Guardián**: hook PreToolUse que bloquea lo catastrófico y pregunta por lo riesgoso, aunque Claude esté en `auto` o `bypassPermissions` |
| Una sola IA puede equivocarse en decisiones grandes | **Revisión por varios modelos**: varias IA opinan por separado y una síntesis reúne coincidencias y diferencias |
| Configurar MCP, plugins y skills es tedioso | **Extensiones**: paquetes con un clic (Esencial, Equipo, Seguridad, Web, Modo autónomo) y 7 skills en español |
| No quieres pagar otra API | **Modelos**: 11 proveedores gratuitos o locales; Clawd elige por calidad disponible y pasa al siguiente si uno falla |

## Límites honestos

- **Linux primero.** Funciona en X11 y XWayland. No hay Wayland nativo (`gtk-layer-shell` queda fuera de esta versión) ni soporte para macOS o Windows.
- **Claude Code es el agente completo.** En OpenCode y Codex Clawd lee sesiones y configura extensiones; la burbuja de permisos y el Guardián son de Claude Code.
- **El modelo local depende de tu RAM.** `clawd models --coder` elige por RAM libre; con 2 GB libres usa `qwen2.5-coder:1.5b` y no promete modelos grandes.
- **Sin telemetría.** Nada sale de tu PC salvo que elijas un proveedor en la nube o una voz de red.
- **Es software temprano.** Hay 154 tests y CI, pero faltan funciones que otros proyectos de mascotas ya tienen.

## Comparación honesta

| | Clawd Desktop 6.4.0 | Clawd on Desk |
|---|---|---|
| Base | Python + GTK3, sin Electron | Electron |
| Plataformas | Linux (X11/XWayland) | Windows, macOS y Linux; SSH y WSL |
| Agentes | Claude Code completo; OpenCode y Codex en lectura + extensiones | Más de 20 agentes |
| Permisos y Guardián | Burbuja + Guardián por niveles en Claude Code | Burbuja, atajo global y auto-aprobación para varios agentes |
| Remoto/móvil | No | Telegram, Feishu/Lark, Slack y PWA |
| Temas e idiomas | Un personaje; docs y skills en español | Temas, importación de mascotas y 7 idiomas |
| Extensiones | MCP, plugins y skills por agente con respaldo y hash | Integraciones y temas |
| Licencia | Código MIT; personaje fuera del MIT | Código AGPL-3.0; arte con derechos reservados |

Ellos tienen más plataformas, agentes y comunidad. Clawd Desktop apuesta por ser liviano, auditable y con gestión verificable de extensiones. Tabla completa, incluyendo alternativas sin mascota: [docs/COMPARACION.md](docs/COMPARACION.md). Kit de lanzamiento: [docs/LANZAMIENTO.md](docs/LANZAMIENTO.md).

## Capturas

Antes y después: v3 (mascota con chat), v4 (Centro de mando), v5 (un clic, Guardián, Modelos y Extensiones) y v6 (tres agentes, extensiones por agente y modelo local para programar).

![Comparación](docs/screenshots/comparacion.png)

| | |
|---|---|
| ![Bienvenida](docs/screenshots/panel-welcome.png) | ![Tutorial](docs/screenshots/panel-tutorial.png) |
| Configuración en un clic con el estado de tu equipo | Tutorial de 8 pasos, cada uno se prueba en vivo |
| ![Revisión](docs/screenshots/panel-council.png) | ![Guardián](docs/screenshots/panel-guard.png) |
| Varias IA opinan y una síntesis las reúne | Niveles de protección y bloqueos recientes |
| ![Modelos](docs/screenshots/panel-models.png) | ![Extensiones](docs/screenshots/panel-extensions.png) |
| Modelos recomendados para tu equipo, gratis | Plugins, MCP y skills por paquetes |
| ![Permiso](docs/screenshots/pet-permission.png) | ![Sesiones](docs/screenshots/panel-sessions.png) |
| Clawd pide permiso por Claude, con el riesgo a la vista | Todas tus sesiones en un vistazo |
| ![Agente](docs/screenshots/panel-agent.png) | ![Actividad](docs/screenshots/panel-activity.png) |
| Tareas en segundo plano con rama, diff y costo | Línea de tiempo de todo lo que hizo Claude |
| ![Ajustes](docs/screenshots/panel-settings.png) | ![Listo](docs/screenshots/pet-done.png) |
| Umbrales, avisos y privacidad | Clawd celebra cuando Claude termina |

## Inicio rápido

```bash
curl -fsSL https://raw.githubusercontent.com/Adriyache32/clawd-desktop/main/get.sh | bash
```

O desde el repo: `cd packages/suite && ./install.sh` (agrega `--yes` para no responder nada, `--menu` para el menú clásico, `--uninstall` para quitarlo).

¿Prefieres navegador? `cd packages/suite && python3 webui.py` abre el instalador web local en `http://127.0.0.1:8765` (mismos pasos, con estado del equipo y registro; [captura](docs/screenshots/webui-instalador.png)).

El instalador hace todo solo:

1. Instala las dependencias (GTK 3, PyGObject, pycairo) con `pacman`, `apt` o `dnf`.
2. Copia Clawd a `~/.local/share/clawd/app`, crea el comando `clawd` y copia las skills.
3. Ejecuta `clawd setup --auto --plugins`: conecta Claude Code (respaldando `settings.json`), activa el Guardián en nivel vigilante, elige un modelo disponible según la RAM e instala las skills y los plugins Esenciales.
4. Deja Clawd como servicio de usuario con arranque automático (o la inicia en segundo plano si no hay systemd).
5. Al abrirla por primera vez aparece la Bienvenida y luego el Tutorial.

Si ya tienes Clawd instalada:

```bash
clawd doctor                # qué agente está instalado y conectado
clawd connect               # conecta el agente que encuentre
clawd connect claude        # solo Claude Code (hooks + statusline, con respaldo)
clawd connect --dry-run     # muestra qué escribiría, sin tocar nada
clawd disconnect claude     # revierte lo que escribió
clawd status                # qué ve Clawd ahora mismo
clawd demo                  # simula una sesión sin gastar tokens
clawd --panel               # abre el Centro de mando
clawd uninstall             # desconecta y deja tu configuración como estaba
clawd setup --auto          # configuración de un clic
clawd models                # modelos recomendados para tu equipo
clawd models --coder        # elige y configura modelo local para programar
clawd key groq gsk_...      # guarda una clave gratis (archivo 0600)
clawd consejo "¿SQLite o Postgres?"
clawd ext pack esencial     # instala un paquete de plugins
clawd super on              # modo autónomo (reversible con off)
```

Reinicia tus sesiones de Claude Code después de conectar.

### Agentes

| Agente | Cómo lo vigila Clawd | Toca su configuración |
|---|---|---|
| **Claude Code** | Hooks y statusline en `~/.claude/settings.json` | Sí, con respaldo y `disconnect` |
| **OpenCode** | Lee su base local; no necesita plugin | Solo al usar `clawd ext add/rm` (con respaldo `.bak-*`) |
| **Codex** | Lee sus sesiones JSONL | Solo al usar `clawd ext add/rm` (con respaldo `.bak-*`) |

`clawd doctor` muestra el estado de los tres en una tabla.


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
| Resumen | Trabajo activo de Claude Code, OpenCode y Codex; límites de 5 h y semanal con proyección, trabajando / esperando, gasto, líneas cambiadas, permisos pendientes y alertas |
| Sesiones | Cada sesión con estado, proyecto, modelo, contexto, costo y última acción |
| Agente | Nueva tarea (carpeta, modo, modelo, tope en US$, rama, ahora o al reinicio), progreso en vivo, resultado, diff, repetir o continuar en la terminal |
| Revisión por varios modelos | Pregunta a varios modelos a la vez; síntesis con coincidencias, diferencias y confianza |
| Guardián | Nivel de protección, modo autónomo, probador de comandos y bloqueos recientes |
| Extensiones | Paquetes de plugins, catálogo, servidores MCP y skills |
| Modelos | Cerebro actual, recomendados para tu RAM y claves, proveedores gratuitos |
| Actividad | Línea de tiempo de herramientas, errores, permisos y compactaciones |
| Bienvenida y Tutorial | Configuración en un clic y 8 pasos guiados |
| Ajustes | Conexión con Claude Code, avisos, sonidos, umbrales y privacidad |

## Agente independiente

Una tarea del agente es una sesión de Claude Code sin terminal:

- Corre `claude -p` con `--permission-mode plan|acceptEdits|auto`, `--max-budget-usd` y tu modelo.
- Si la carpeta es un repo git, crea la rama `clawd/<tarea>-<id>` para que nada toque tu rama de trabajo.
- Al terminar guarda resultado, costo y diffstat. Puedes repetirla, cancelarla o continuarla en la terminal con `claude --resume`.
- Con el interruptor **Revisión por varios modelos**, varias IA planifican antes de que Claude empiece y revisan el diff al terminar.
- Desde el chat de la mascota: `! agrega tests para src/cart.ts`.

## Guardián

Un hook `PreToolUse` que responde en unos 60 ms y funciona aunque Claude esté en modo automático:

| Nivel | Bloquea | Pregunta |
|---|---|---|
| Apagado | Nada | Nada |
| Vigilante (por defecto) | Lo catastrófico (`rm -rf ~`, `mkfs`, `dd` a un disco, fork bombs, `push --force` a main) | Lo riesgoso: `sudo`, `curl \| sh`, leer `.env` o claves, `git reset --hard`... |
| Estricto | Lo catastrófico y lo riesgoso | Cualquier comando que no reconozca como seguro |

El **modo autónomo** aprueba solo lo claramente seguro (lecturas, tests y ediciones dentro del proyecto) para que Claude no se detenga por trivialidades, deja las tareas del agente en modo automático con plan y revisión por varios modelos, y mantiene el Guardián bloqueando lo peligroso. `clawd super off` deja todo como estaba.

## Revisión por varios modelos

Inspirado en los "LLM councils": la pregunta va en paralelo a 3 modelos de proveedores distintos, cada uno responde sin ver a los demás y una síntesis las reúne con coincidencias, diferencias y nivel de confianza. Úsalo desde el panel, con `consejo: <pregunta>` en el chat o con `clawd consejo`.

## Extensiones

| Paquete | Qué trae |
|---|---|
| Esencial | superpowers, context7, claude-md-management, commit-commands |
| Equipo | feature-dev, pr-review-toolkit, github |
| Seguridad | security-guidance |
| Web | playwright, frontend-design |
| Modo autónomo | lo recomendado de todos |

Además, servidores MCP con un clic y 7 skills en español: revisión de código, tests primero, commit y PR, auditoría de seguridad, explicar código, depurar un bug y traspaso de sesión.

### Extensiones en el agente conectado

```bash
clawd ext list                       # plugins, MCP y skills de los tres agentes
clawd ext list opencode              # solo OpenCode
clawd ext add mcp memory opencode    # escribe en su configuración, con respaldo .bak-*
clawd ext rm mcp memory opencode     # revierte
clawd ext add skill depurar-bug codex  # copia la skill y registra origen + hash
```

Cada cambio de configuración deja un respaldo y las skills instaladas por Clawd llevan un marcador `.clawd` con su origen y SHA-256; si el hash no coincide, `ext list` lo avisa. Un plugin puede declarar poses, comandos y panel en `clawd-plugin.json`: Clawd lee ese manifiesto como datos y no ejecuta código de terceros dentro de la mascota.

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

Además de vigilar a los tres agentes, Clawd sigue siendo una mascota: se sienta a teclear cuando Claude, OpenCode o Codex trabajan y la burbuja dice en qué proyecto, levanta los brazos cuando necesita tu atención, se preocupa cuando hay un atasco, celebra cuando termina, duerme cuando no usas el PC y se pone audífonos si suena música.

Escribe en la barra bajo Clawd:

| Escribes | Qué pasa |
|---|---|
| `uso`, `sesiones`, `panel`, `demo` | Resumen de límites, sesiones activas, abre el panel o simula una sesión |
| `! <tarea>` | Lanza la tarea con el agente de Claude Code (o OpenCode si no hay `claude`) |
| `abre youtube`, `abre la terminal`, `busca <tema>` | Abre apps o busca en el navegador |
| `sube el volumen`, `captura`, `bloquea`, `calla`, `habla` | Atajos del sistema |
| `consejo: <pregunta>` | Convoca la revisión por varios modelos |
| `modelos`, `guardián`, `extensiones`, `tutorial`, `modo autónomo` | Abre esa sección o alterna el modo |
| Cualquier pregunta | Responde el modelo disponible de mayor calidad |

## Modelos

Clawd no depende de un solo proveedor. Prueba en orden el cerebro que elegiste, Ollama local (si lo prefieres), y los proveedores gratuitos con clave guardada; si no hay ninguna, usa Pollinations, que no pide cuenta.

| Proveedor | Costo | Clave |
|---|---|---|
| Ollama | gratis, en tu PC | no |
| Google AI Studio (Gemini) | gratis con límites | `GEMINI_API_KEY` |
| Groq | gratis con límites | `GROQ_API_KEY` |
| OpenRouter (modelos `:free`) | gratis, unas 50 peticiones al día sin crédito ([límites](https://openrouter.ai/docs/api_reference/limits)) | `OPENROUTER_API_KEY` |
| Cerebras, Mistral, Cohere, Z.ai, NVIDIA NIM | planes gratuitos | su variable o `clawd key` |
| Pollinations | gratis, sin cuenta | no |
| Claude (tu Claude Code) | tu plan | no |

Las claves se guardan en `~/.config/clawd/keys.json` con permisos 0600. Los límites gratuitos cambian seguido; revisa la [colección de modelos gratis de OpenRouter](https://openrouter.ai/collections/free-models).

### Modelos locales

El instalador recomienda uno según tu RAM. Cualquier otro modelo de Ollama también sirve: elige **Otro** y escribe su nombre.

Para programar, `clawd models --coder` elige por RAM **libre** (no por la total), muestra tamaño y licencia antes de bajar nada y lo deja como cerebro:

```bash
clawd models --coder              # recomienda y configura
clawd models --coder --download   # anuncia tamaño/licencia y descarga
```

Con 7 GB de RAM y 2 GB libres elige `qwen2.5-coder:1.5b` (986 MB, Apache-2.0). El `3b` queda fuera por licencia de investigación. Tras cada respuesta deja el modelo con `keep_alive: 30s` para liberar RAM. Medidas reproducibles en [docs/measurements.md](docs/measurements.md).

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
| ElevenLabs | nube | calidad alta | clave en `~/.config/clawd/eleven.key` o `MASCOT_ELEVEN_KEY` |
| **ElevenLabs gratis** ([`free-elevenlabs`](https://github.com/free-elevenlabs/free-elevenlabs)) | 0 (router local) | natural, sin clave | `uv tool install git+https://github.com/free-elevenlabs/free-elevenlabs` y `free-elevenlabs serve` |
| Piper | ~180 MB | natural, offline | `MASCOT_TTS=piper` |
| espeak-ng | ya instalado | robótica | respaldo automático |
| Pocket-TTS | ~2 GB | muy buena, clona voz | `pip install "pocket-tts[audio]"` |

Con `MASCOT_TTS=auto` usa ElevenLabs si hay clave, si no el router gratis, si no Piper, y si no espeak-ng.

### ElevenLabs gratis (5.5 M de caracteres al mes, $0)

El router [`free-elevenlabs`](https://github.com/free-elevenlabs/free-elevenlabs) (Apache-2.0) expone una API compatible con OpenAI delante de las capas gratuitas de Google y Azure, más voces locales (Kokoro, Piper) y las voces de Edge sin cuenta. Clawd habla con él en `http://127.0.0.1:8790/v1/audio/speech`.

```bash
uv tool install git+https://github.com/free-elevenlabs/free-elevenlabs
free-elevenlabs serve          # queda en 127.0.0.1:8790
# opcional: claves gratuitas propias para las capas neuronales
export GOOGLE_TTS_API_KEY=...  # +1 M caracteres Neural2/mes
export AZURE_SPEECH_KEY=...    # +500 k caracteres neuronales/mes
```

- Voz por defecto: `es-MX-DaliaNeural` (`MASCOT_FREE_VOICE` para cambiarla; también acepta alias tipo `alloy` o `kokoro:af_heart`).
- Con `MASCOT_TTS=free` Clawd arranca el servidor sola si el binario está instalado.
- `MASCOT_FREE_AUTOSTART=1` hace lo mismo en modo `auto`.
- Si el servidor no responde, cae a Piper y luego a espeak-ng sin interrumpir.
- Nota de derechos: Edge-TTS es un endpoint no oficial y su uso comercial es dudoso; Kokoro y Piper son libres. El router etiqueta cada respuesta.

## Configuración

Todo se ajusta con variables de entorno o en `~/.config/clawd/profile.env`. Los perfiles de [`packages/normal`](packages/normal) y [`packages/optimized`](packages/optimized) traen valores listos.

| Variable | Por defecto | Para qué |
|---|---|---|
| `MASCOT_OLLAMA_MODEL` | `qwen2.5:1.5b` | Modelo que usa |
| `MASCOT_API` | `auto` | `auto` (cadena de proveedores), `ollama` o `nvidia` (modo antiguo) |
| `MASCOT_OLLAMA` | `http://localhost:11434` | Dirección de Ollama |
| `MASCOT_RAM_GUARD` | `on` | Regulador de RAM |
| `MASCOT_TTS` | `auto` | `auto`, `eleven`, `free`, `piper`, `pocket`, `espeak` u `off` |
| `MASCOT_FREE_URL` | `http://127.0.0.1:8790` | Router free-elevenlabs |
| `MASCOT_FREE_VOICE` | `es-MX-DaliaNeural` | Voz del router gratis |
| `MASCOT_FREE_MODEL` | `tts-1` | `tts-1` (routing automático) o un proveedor (`edge`, `kokoro`, `piper`, `google`, `azure`) |
| `MASCOT_FREE_AUTOSTART` | `0` | `1` arranca el servidor solo en modo `auto` |
| `MASCOT_USER_NAME` | tu nombre de usuario del sistema | Cómo te llama Clawd |
| `MASCOT_BROWSER`, `MASCOT_TERMINAL`, `MASCOT_FILES` | se detectan solos | Apps que abre |
| `MASCOT_OPENCODE`, `MASCOT_AGENT_MODEL` | `opencode` del PATH | Agente para las órdenes con `!` |

## Estructura

| Ruta | Qué es |
|---|---|
| [`packages/mascot/claude-mascot.py`](packages/mascot/claude-mascot.py) | La mascota (GTK 3 + cairo) |
| [`packages/mascot/clawd/`](packages/mascot/clawd) | `core` (estado y alertas), `bridge` (hooks, statusline y CLI), `ipc`, `agent`, `guard`, `providers`, `council`, `extensions`, `onboarding`, `panel`, `panel_more`, `notify` |
| [`packages/mascot/skills/`](packages/mascot/skills) | Skills en español para Claude Code |
| [`get.sh`](get.sh) | Instalación en una línea |
| [`packages/mascot/tests/`](packages/mascot/tests) | Tests sin GTK, con un `claude` falso |
| [`packages/suite`](packages/suite) | Instalador de terminal, instalador web opcional y LobeChat |
| [`packages/normal`](packages/normal), [`packages/optimized`](packages/optimized) | Perfiles de configuración |

```bash
python3 -m unittest discover -s packages/mascot/tests
```

## Contribuir

Los issues y pull requests son bienvenidos. Ver [CONTRIBUTORS.md](CONTRIBUTORS.md) y [CHANGELOG.md](CHANGELOG.md). Autor y mantenedor: **Adriyache32**.

## Licencia

Código bajo [MIT](LICENSE).

El personaje Clawd es de Anthropic y esta licencia no lo cubre: es un homenaje
no oficial, sin afiliación ni respaldo. Condiciones completas en [NOTICE](NOTICE).
