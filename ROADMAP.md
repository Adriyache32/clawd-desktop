# Hoja de ruta

Cada sprint dura **una semana** y termina en un release etiquetado. La regla es
simple: si no está probado en una máquina real, no entra en el release; se queda
en el sprint siguiente.

Criterio de tamaño: un sprint produce algo que un usuario puede probar y
describir en una frase.

## Estado

| Versión | Estado | Qué añade |
|---|---|---|
| 6.0.0 | publicado | `clawd connect` y `clawd doctor` para Claude Code, OpenCode y Codex; NOTICE; copy sin relleno |
| 6.1.0 | publicado | Extensiones en el agente conectado |
| 6.2.0 | publicado | Modelo local para programar |
| 6.3.0 | publicado | Documentación y salida |
| 6.3.5 | en revisión | Cambios menores: `clawd --version`, copy visible, regla de versiones e instalador web rediseñado |
| 6.4.0 | publicado | Trabajo activo: la mascota vigila a Claude Code, OpenCode y Codex |
| 6.6.0 | publicado | Orquestador de agentes: CLIs y apps con permisos tipo Android |

## Sprint 5 — 6.6.0, orquestador de agentes y apps

**Objetivo:** Clawd abre y dirige agentes y apps (Claude Code, Codex, OpenCode, Claude web, ChatGPT, Gemini, Perplexity), asigna misiones y pide permisos tipo Android antes de actuar. Nada oculto.

| Tarea | Hecho cuando |
|---|---|
| `clawd/agent_apps.py` | Registro de apps: nombre, tipo (cli/web/desktop), comando/URL, permisos que pide |
| `clawd/permissions.py` | Permisos tipo Android: siempre / esta_vez / denegar, persistidos |
| `clawd/mission.py` | Modelo de misión: objetivo, app, archivos, comandos, presupuesto, estado |
| `clawd/disclosure.py` | Aviso de capacidades antes de ejecutar: burbuja + notificación + panel |
| `clawd/orchestrator.py` | Lanza misiones, gestiona cola, consulta Guardián antes de comandos de shell |
| CLI | `clawd apps list|add`, `clawd permissions list|permit`, `clawd mission <objetivo> --app <nombre> [--archivos a,b] [--presupuesto N]` |
| Mensajes | Sesiones inactivas >10 min no aparecen en la burbuja; burbuja rota frases sin actividad |
| Tests | 154 tests, pyflakes/py_compile/bash -n limpios, probado en máquina real |

## Sprint 1 — 6.1.0, extensiones en el agente correcto

**Objetivo:** instalar plugins, servidores MCP y skills donde el usuario los va a
usar, no solo en Claude Code.

| Tarea | Hecho cuando |
|---|---|
| `clawd ext list` | Muestra plugins, MCP y skills del agente conectado, con origen |
| `clawd ext add mcp <nombre>` | Escribe en la ruta del agente y se revierte con `clawd ext rm` |
| `clawd ext add skill <nombre>` | Copia la skill a la ruta del agente; sin sobrescribir una propia |
| Manifiesto `clawd-plugin.json` | Un plugin declara poses, comandos y panel; sin ejecutar código ajeno en la mascota |
| Verificación | Hash y origen antes de instalar; error claro si no coincide |

## Sprint 2 — 6.2.0, modelo local que no se coma la RAM

**Objetivo:** un modelo de programación que quepa y se descargue solo cuando se
pida.

| Tarea | Hecho cuando |
|---|---|
| `clawd models --coder` | Recomienda por RAM disponible y lo deja configurado |
| Descarga anunciada | Muestra tamaño y licencia antes de bajar nada |
| Descarga de memoria | Vuelve a `keep_alive` corto al terminar la respuesta |
| Medición | `docs/measurements.md` con RSS medido y el comando para repetirlo |

Modelo para esta máquina (7 GB de RAM, 2 GB libres): `qwen2.5-coder:1.5b`
(986 MB, Apache-2.0). El `3b` queda fuera por licencia de investigación.

## Sprint 3 — 6.3.0, salida

**Objetivo:** que alguien que nunca oyó de Clawd entienda qué hace en diez
segundos y lo pueda probar sin cuenta.

| Tarea | Hecho cuando |
|---|---|
| README de aterrizaje | Frase, captura, instalación de una línea, límites y comparación honesta |
| Comparación | Tabla con Clawd on Desk y las alternativas, incluyendo lo que ellos tienen y nosotros no |
| Kit de lanzamiento | Texto para Show HN, tres subreddits y ficha para el registro de MCP |
| Paquete | `.deb` o AppImage reproducible (`packaging/`) |

## Sprint 4 — 6.4.0, la mascota vigila a los tres agentes

**Objetivo:** saber de un vistazo qué agente está trabajando y en qué, sin abrir
cada terminal.

| Tarea | Hecho cuando |
|---|---|
| Detector `clawd/activity.py` | Detecta trabajo activo en Claude Code, OpenCode y Codex; si falta una fuente, degrada sin romper |
| Burbuja | Con trabajo activo, la burbuja dice «<agente> trabaja en <proyecto>» |
| Centro de mando | Tarjeta de actividad arriba del Resumen, con agente, proyecto y detalle |
| Tests | `tests/test_activity.py` sin GTK, incluido el esquema v2 de OpenCode |

## Reglas de release

1. Rama corta por tarea, PR pequeño, CI verde.
2. Un release cada 5 a 7 días si hay cambios; si no, no se publica nada.
3. Notas de release con tres bloques: qué cambia, qué límite tiene y qué se
   probó.
4. Un cambio de configuración de otro programa siempre con respaldo y orden de
   reversión documentada.

## Fuera de la hoja de ruta

- Wayland nativo para la ventana (`gtk-layer-shell`): otro motor de dibujo.
- Aprobación remota desde el móvil.
- Soporte de macOS y Windows: Linux primero, sin promesas.
