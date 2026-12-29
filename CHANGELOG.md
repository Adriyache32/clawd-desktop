# Cambios

## 6.6.1

- Contraste de los avatares sprite en el panel: disco marfil translúcido y aro teal pálido para que las siluetas de los mini agentes destaquen sobre la paleta tinta.
- Los avisos de fallo de misión usan prioridad normal (no crítica) para no quedar fijos en el escritorio.

## 6.6.0

Orquestador de agentes: Clawd abre y dirige agentes y apps, con permisos tipo Android.

- Nuevo módulo `clawd/orchestrator.py`: lanza misiones a cualquier agente registrado (CLI o app), gestiona cola, captura resultado y diffstat. Consulta al Hub antes de lanzar para no pisar sesiones activas del usuario.
- Registro de apps de agentes (`clawd/agent_apps.py`): CLIs (claude, codex, opencode) y apps web/desktop (Claude, ChatGPT, Gemini, Perplexity y otras). Cada app declara tipo, comando/URL, icono y permisos que pide.
- Permisos tipo Android (`clawd/permissions.py`): cada permiso tiene decisión `siempre` / `esta_vez` / `denegar`. Al lanzar una misión se muestran los permisos pendientes y el usuario decide. Nada oculto.
- Aviso de capacidades (`clawd/disclosure.py`): antes de ejecutar, Clawd dice qué app va a usar, qué archivos tocará, qué comandos ejecutará y qué coste puede generar. Se muestra en burbuja + notificación + panel.
- Modelo de misión (`clawd/mission.py`): objetivo, app, archivos objetivo, comandos permitidos, presupuesto USD, estado, resultado. Persistido en `~/.local/share/clawd/missions.json`.
- CLI nueva: `clawd apps list|add`, `clawd permissions list|permit`, `clawd mission <objetivo> --app <nombre> [--archivos a,b] [--presupuesto N]`, `clawd mission list|cancel <id>`.
- Guardián valida comandos de shell de las misiones; si dice no, la misión se detiene y se registra.
- Log de auditoría implícito: permisos otorgados/denegados y misiones se persisten en JSON para sobreviver a reinicios.
- Sesiones inactivas hace más de 10 minutos no aparecen en la burbuja; la burbuja rota frases cuando no hay actividad (no se queda estancada con mensajes de hace tiempo).
- Nueva UI del Centro de mando (`clawd/orchestrator_ui.py`): pestañas «Apps de agentes» y «Misiones», paleta Hallownest (tinta, capa teal, marfil; sin naranja ni borde gris), avatares sprite por mini agente, permisos con botones «Siempre / Esta vez / Denegar», aviso de capacidades aprobable desde el panel, formulario de misión y cancelación.
- Sprites reales integrados por contexto (`packages/mascot/assets/sprites/`): 6 poses del personaje, 5 fases de esfuerzo durante el trabajo, siluetas de corazones al acariciar, y siluetas de espíritus como avatares de mini agentes y marca del panel. Burbuja y personaje sin naranja.
- Orquestador: comando correcto por CLI (`codex exec`, `opencode run`, `claude -p`), búsqueda de binarios del usuario aunque systemd no los traiga en `PATH`, filtro de ruido de hooks en el resultado, avisos persistentes en `disclosures.json` y respeto explícito de la decisión antes de ejecutar.
- Texto vivo de la mascota: rota frases nuevas cada ~6 s según estado sin pisar la escritura ni el silencio; comenta avisos y misiones reales del orquestador.
- Versión del módulo: 6.6.0. Suite de tests: 159 (pyflakes, py_compile, bash -n limpios).

## 6.4.0

La mascota vigila a los tres agentes: trabajo activo detectado y visible.

- Nuevo módulo `clawd/activity.py`: detecta trabajo activo en Claude Code (hooks y archivos de `~/.claude/projects`), OpenCode (base local, solo lectura) y Codex (sesiones de `~/.codex`), con procesos de un solo disparo (`claude -p`, `opencode run`) como respaldo. Si falta un archivo, una tabla o cambia el formato, degrada y no rompe la mascota.
- Compatibilidad con OpenCode v2: lee `session_v2` (título y carpeta reales, sesiones archivadas fuera) y deja la tabla `message` de v1, que queda congelada tras la migración, como respaldo; gana la marca más reciente.
- La mascota conserva el diseño de la línea 6.3; con trabajo activo adopta la pose de trabajo y la burbuja dice «Claude Code / OpenCode / Codex trabaja en <proyecto>».
- Centro de mando: tarjeta de actividad arriba del Resumen con agente, proyecto y detalle; se refresca sola y sin parpadeo.
- Copy visible: «cerebro» pasa a «modelo» en la bienvenida, el tutorial, la página Modelos y el chat de la mascota; fuera «📣» de los avisos.
- 14 tests nuevos (`tests/test_activity.py`, sin GTK, incluido el esquema v2 de OpenCode); suite: 154.

## 6.3.5

Cambios menores sobre la línea 6.3.

- Instalador web rediseñado como flujo de 4 pasos (Sistema, Modelo, Instalación, Conexión): navegación lateral con estado, panel de diagnóstico del equipo, registro de acciones con tiempo transcurrido, resumen antes de instalar y confirmación de desinstalación en la propia página.
- La UI usa solo el estado real de `/api/status`: sin estrellas de «inteligencia», emojis, gradientes ni recursos externos. Añade `aria-live`, foco visible y `prefers-reduced-motion`.
- Catálogo del instalador: `qwen2.5:3b` fuera por licencia de investigación; los modelos muestran tamaño, nivel y licencia. Nube separada como NVIDIA NIM (sin descarga local) con `clawd key nvidia <clave>`.
- Backend del instalador: `version`, catálogo, detección de Claude conectado, modelo configurado en la unidad systemd; cabeceras `Content-Security-Policy`, `nosniff`, `no-store` y `Referrer-Policy`; icono en `/favicon.ico`.
- `clawd --version` muestra la versión del módulo (también `-V` y `version`).
- Esquema de versiones de tres números documentado en `docs/PROCESO.md`: mayor, mejora o arreglos, cambios menores.
- Copy visible: «Super poder» pasa a «Modo autónomo» y las etiquetas visibles de «Consejo» pasan a «Revisión por varios modelos». Los comandos `super` y `consejo` siguen funcionando como alias.
- Documentación y paquete actualizados a 6.3.5.
- 17 tests nuevos (versión, instalador web); suite: 140.

## 6.3.0

Salida: README de aterrizaje, comparación honesta, kit de lanzamiento y `.deb`.

- README con frase, captura, instalación de una línea, límites honestos y comparación con Clawd on Desk.
- `docs/COMPARACION.md` reescrita para v6.3: qué tenemos, qué tienen ellos y qué nos falta.
- `docs/LANZAMIENTO.md`: textos para Show HN, r/ClaudeAI, r/LocalLLaMA y r/linux; ficha borrador para el registro de MCP (sin publicarla hasta que exista servidor y paquete).
- `packaging/build-deb.sh`: `.deb` de arquitectura `all` reproducible sin `dpkg-deb`; `packaging/README.md` con instalación y reversión.
- Versión del módulo a 6.3.0.

## 6.2.0

Modelo local para programar, elegido por RAM libre.

- `clawd models --coder`: recomienda `qwen2.5-coder` según `MemAvailable` y lo deja configurado como cerebro (`brain` + `coder_model`).
- Tabla `CODER_MODELS`: `0.5b` (397 MB), `1.5b` (986 MB) o `7b` (4685 MB), todos Apache-2.0; `3b` excluido por licencia de investigación.
- `--download` anuncia modelo, tamaño, licencia y origen antes de descargar; sin el flag no baja nada.
- `keep_alive: 30s` al terminar cada respuesta de Ollama (`release_ollama`).
- `docs/measurements.md`: RSS medido en esta máquina (runner 1120.8 MB; descargado tras 35 s) y comandos para repetirlo.
- 11 tests nuevos.

## 6.1.0

Extensiones en el agente que uses.

- `clawd ext list [agente]`: plugins, MCP y skills de Claude Code, OpenCode y Codex, con origen y estado del hash.
- `clawd ext add|rm mcp <nombre> [agente]`: escribe en OpenCode (`mcp.servers`) o Codex (`config.toml`) con respaldo `.bak-*` y se revierte con `rm`.
- `clawd ext add|rm skill <nombre> [agente]`: copia las skills de Clawd a la carpeta del agente; nunca pisa una skill propia.
- Instalación verificable: cada skill instalada guarda origen y SHA-256 en `.clawd`; `verify_skill` detecta cambios.
- Manifiesto `clawd-plugin.json`: solo datos (poses permitidas, comandos `clawd ...`, panel); rechaza claves de código ejecutable.
- 18 tests nuevos.

## 6.0.0

Tres agentes, un solo comando, y el relleno fuera.

- `clawd connect` detecta y conecta Claude Code, OpenCode y Codex. `--dry-run` muestra lo que haría; `clawd disconnect` revierte.
- `clawd doctor`: tabla con agente, instalado, conectado y ruta, más el estado de la mascota.
- OpenCode y Codex se leen desde sus archivos locales: no se escribe nada en su configuración.
- NOTICE: el MIT cubre el código, no el personaje de Anthropic ni sus marcas.
- Copy sin relleno: fuera «se configura sola», «super poder», «la mejor» y «sin que se note». El modo pasa a llamarse «autónomo».
- El «Consejo» deja de tener presidenta; habla de síntesis.
- Descripciones de las 7 skills reescritas, con los disparadores intactos.
- 11 tests nuevos.

## 5.1.0

Voz gratis de ElevenLabs.

- Nuevo motor `MASCOT_TTS=free`: usa el router [`free-elevenlabs`](https://github.com/free-elevenlabs/free-elevenlabs) (Apache-2.0) en `127.0.0.1:8790`, que junta las capas gratuitas de Google y Azure, las voces de Edge sin cuenta y las locales de Kokoro/Piper. Sin clave y con 5,5 M de caracteres al mes.
- En `auto` entra justo después de ElevenLabs con clave y antes de Piper; si el servidor no responde, la cadena sigue igual que antes.
- Voz por defecto `es-MX-DaliaNeural`; `MASCOT_FREE_VOICE`, `MASCOT_FREE_URL`, `MASCOT_FREE_MODEL` y `MASCOT_FREE_AUTOSTART` para ajustarla.
- La reproducción de MP3 queda en `_play_mp3()`, compartida con ElevenLabs (mpv, ffplay o mpg123).
- 7 tests nuevos (`tests/test_voz_gratis.py`).

## 5.0.1

Arreglos para Wayland y para la línea de comandos.

- **Sensores**: `idle_ms()` ya no revienta cuando `xprintidle` responde texto (`screen saver extension not supported`, típico bajo XWayland). Antes el hilo de sensores moría al arrancar y la mascota se quedaba sin dormir, sin pose de música y sin detectar trabajo.
- **Wayland**: sin `xprintidle` se mide la quietud con `hyprctl cursorpos` (Hyprland), con acumulación propia del tiempo de inactividad.
- **Robustez**: cada sensor del bucle corre aislado; si uno falla, los demás siguen vivos.
- **CLI**: `clawd --help` (y `-h`, `help`) imprime la ayuda en vez de abrir la ventana.
- 6 tests nuevos (`tests/test_sensores.py`).

## 5.0.0

Clawd se configura con un comando y suma seguridad, varios cerebros y extensiones.

- Instalación en una línea (`get.sh`) y un solo paso: `install.sh` pregunta una vez (o ninguna con `--yes`) y ejecuta `clawd setup --auto --plugins`.
- Bienvenida con estado del equipo y Tutorial de 8 pasos que se prueban en vivo.
- Guardián: hook PreToolUse con niveles relajado / vigilante / estricto, bloqueos recientes y probador de comandos.
- Modo super poder reversible (`clawd super on|off`).
- Consejo: varios modelos opinan en paralelo y una presidenta sintetiza; también planifica y revisa tareas del agente.
- 11 proveedores de modelos gratuitos o locales con recomendación según tu RAM y claves guardadas con permisos 0600.
- Extensiones: paquetes de plugins, servidores MCP y 7 skills en español.
- Nuevas páginas del panel: Consejo, Guardián, Extensiones, Modelos, Bienvenida y Tutorial.
- CLI: `setup`, `models`, `key`, `consejo`, `ext`, `super`.
- 70 tests (35 nuevos).

## 4.0.0

Clawd pasa de mascota a copiloto de Claude Code.

- Conexión con Claude Code por hooks y statusline (`clawd install`, `uninstall`, `status`, `demo`), con respaldo de `settings.json` y statusline previa encadenada.
- Aprobación de permisos desde la burbuja o el panel (Permitir / Siempre / Denegar), con nivel de riesgo del comando.
- Límites de 5 h y semanal con proyección de cuándo llegas al 100%.
- Alertas: permiso pendiente, Claude esperando, terminó, atasco por errores repetidos, contexto alto, compactación y costo al retomar.
- Centro de mando GTK: Resumen, Sesiones, Agente, Actividad y Ajustes.
- Agente independiente con `claude -p`: rama git propia, modos plan / editar / automático, tope de gasto, cola para cuando se reinicie el límite.
- Poses nuevas: alerta, preocupada, triste y feliz.
- Notificaciones y sonidos del escritorio.
- Instalador: copia el paquete completo, crea el comando `clawd`, ofrece conectar Claude Code y deja Ollama como opcional.
- 35 tests y CI con pyflakes.

## 3.x

- Mascota con chat local (Ollama), regulador de RAM, voz e instalador de terminal y web.
