# Diseño: Clawd 6.6.0 — Orquestador de agentes (CLIs + apps) con permisos tipo Android

## Intent

Convertir Clawd de "mascota que vigila" a **orquestador que dirige**. Puede abrir un agente (Claude Code, Codex, OpenCode, o apps como Claude web, ChatGPT, Gemini, Perplexity y otras), asignarle una misión con objetivo y restricciones, ejecutarla y reportar el resultado. Todo con un **aviso de capacidades previo** (tipo Android): antes de actuar, Clawd dice qué agente/app va a usar, qué archivos va a tocar, qué comandos va a ejecutar y qué coste puede generar; el usuario lo aprueba o lo rechaza. Nada oculto.

## Metas

- Registro de agentes y apps: CLIs (claude, codex, opencode) y apps (web/desktop).
- Misiones: objetivo, agente/app, archivos objetivo, comandos permitidos, presupuesto USD, estado, resultado.
- Permisos tipo Android: cada app declara qué quiere (archivos:leer, archivos:escribir, shell:ejecutar, red:acceder, aprobar:comandos). Al lanzar una misión se muestra diálogo: permitir siempre / solo esta vez / denegar. Las decisiones se guardan y respetan.
- Aviso de capacidades: burbuja + notificación + panel antes de cada misión.
- Guardián filtra comandos de shell de las misiones; si dice no, la misión se detiene y se registra.
- Log de auditoría append-only: cada permiso otorgado/denegado, cada misión iniciada/completada/fallida, con timestamp, app, archivos, comandos, coste.
- CLI: `clawd apps list|add|permit`, `clawd mission <objetivo> --app <nombre> --archivos <rutas> --presupuesto <usd>`, `clawd mission list|cancel <id>`.
- Panel: pestañas "Apps de agentes" y "Misiones".

## No-metas

- Servidor central en la nube (todo local por defecto).
- Autenticación OAuth/SSO.
- Interfaz web propia (se usa panel GTK + CLI).

## Restricciones (PROCESO.md)

- Solo stdlib en `clawd/`. Sin dependencias nuevas sin justificarlo en el PR.
- Ninguna función externa rompe a un agente si falla; degrada.
- Cambios de configuración dejan respaldo y reversión documentada.
- Versión de 3 números: pasa a `6.6.0`.
- Un PR, un tema. CI verde (`py_compile`, `pyflakes`, `unittest`, `bash -n`).
- Pruebas en máquina real antes de mergear.

## Módulos nuevos en `clawd/`

| Módulo | Qué hace |
|--------|----------|
| `mission.py` | Modelo de misión (objetivo, app, archivos, comandos, presupuesto, estado, resultado) + persistencia en `~/.local/share/clawd/missions.json`. |
| `permissions.py` | Modelo de permisos tipo Android (permiso, decisión, alcance: siempre/esta_vez/denegar) + persistencia. |
| `agent_apps.py` | Registro de apps de agentes: nombre, tipo (cli/web/desktop), comando o URL, icono, estado, última misión, permisos declarados. |
| `disclosure.py` | Aviso de capacidades: resumen de la misión antes de ejecutar; devuelve accept/reject. |
| `orchestrator.py` | Lanza misiones como procesos, gestiona cola, captura resultado y diffstat, consulta Hub antes de lanzar para no pisar sesiones activas. |

## Integración con lo existente

- `Hub` (core.py) expone `snapshot()` que ahora incluye misiones, apps y permisos pendientes.
- `Guardian` (guard.py) filtra comandos de shell de las misiones.
- `config.json` gana sección `orchestration` (apps registradas, permisos otorgados, nivel de aviso) con respaldo y reversión.
- Servidor IPC (`claude-mascot.py`) atiende nuevos tipos: `apps.list`, `apps.add`, `apps.permit`, `mission.create`, `mission.list`, `mission.cancel`, `disclosure.show`.

## Riesgos y mitigaciones

- **Rendimiento:** el orquestador lanza procesos externos; no bloquea la mascota (hilo separado).
- **Complejidad:** todo desactivado por defecto; se activa con flags en config.json.
- **Retrocompatibilidad:** config.json actual sigue funcionando sin cambios.

## Qué deja al builder (tú, al aprobar)

- Formato exacto de reglas de política (YAML embebido en config o archivo separado).
- Si las notificaciones van por webhook genérico o integración específica (Slack/Teams) primero — dejadas para 6.6.1 si se pide.

---

**Estado:** aprobado por el usuario ("dale con todo"). Versión objetivo: `6.6.0`.