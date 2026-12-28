# Antes y después: v3 → v4 → v5

![Comparación](screenshots/comparacion.png)

| | v3 (original) | v4 | v5 (actual) |
|---|---|---|---|
| Qué es | Mascota de escritorio con chat | Copiloto de Claude Code con Centro de mando | Copiloto que se configura sola, con Guardián, Consejo, modelos gratis y extensiones |
| Para quién | Uso personal | Quien usa Claude Code a diario | Personas y equipos que usan Claude Code, sin tener que configurar nada |
| Instalación | Clonar y menú con varias preguntas | Clonar y menú, conecta Claude Code si aceptas | `curl ... get.sh \| bash`: una pregunta (o ninguna con `--yes`) y queda todo listo |
| Primer uso | Sin guía | Sin guía | Bienvenida con estado del equipo y Tutorial de 8 pasos que se prueban en vivo |
| Claude Code | No se conecta | Hooks y statusline: sesiones, permisos, límites, alertas | Igual que v4, y además el Guardián y la configuración automática |
| Seguridad | Claves en archivos 600 | Riesgo del comando en cada permiso; instalador web con token | Guardián PreToolUse (apagado / vigilante / estricto) que bloquea lo catastrófico incluso en modo automático; claves en `keys.json` 0600 |
| Modelos | Ollama local y NVIDIA | Ollama local y NVIDIA | 11 proveedores (Ollama, Gemini, Groq, OpenRouter `:free`, Cerebras, Mistral, Cohere, Z.ai, NVIDIA, Pollinations sin clave, Claude), con recomendación según tu RAM y cambio automático si uno falla |
| Varias IA | No | No | Consejo: 3 modelos opinan en paralelo y una presidenta sintetiza; también planifica y revisa las tareas del agente |
| Agente | Órdenes con `!` a OpenCode | `claude -p` en rama propia, tope de gasto, cola al reinicio del límite | Igual que v4, con plan y revisión del Consejo opcionales |
| Extensiones | No | No | Paquetes de plugins con un clic, servidores MCP y 7 skills en español |
| Modo super poder | No | No | Aprueba lo seguro, agente en automático con Consejo; reversible |
| Panel | No | Resumen, Sesiones, Agente, Actividad, Ajustes | Además Consejo, Guardián, Extensiones, Modelos, Bienvenida y Tutorial |
| CLI | No | `install`, `uninstall`, `status`, `demo` | Además `setup`, `models`, `key`, `consejo`, `ext`, `super` |
| Código Python | 871 líneas | 4.308 líneas | 7.069 líneas |
| Tests | 0 | 35 | 70 |
| CI | No | Compilación, pyflakes, tests, shell | Igual, con los tests de v5 |

## Capturas

| v3 | v4 | v5 |
|---|---|---|
| ![v3](screenshots/v3/pet.png) | ![v4](screenshots/v4/panel-overview.png) | ![v5](screenshots/panel-overview.png) |
| | ![v4 permiso](screenshots/v4/pet-permission.png) | ![v5 consejo](screenshots/panel-council.png) |
| | ![v4 agente](screenshots/v4/panel-agent.png) | ![v5 guardián](screenshots/panel-guard.png) |

Las capturas de v4 y v5 usan datos de demostración (sesiones, claves y respuestas simuladas) para no gastar tokens.

## Inspiración

- [OpenJarvis](https://github.com/open-jarvis/OpenJarvis) y [OpenUltron](https://github.com/codeWithNitish01/OpenUltron): asistentes que se instalan solos y combinan varios modelos.
- Quejas frecuentes de usuarios de Claude Code en [r/ClaudeAI](https://www.reddit.com/r/ClaudeAI/comments/1rrp18n/what_are_your_biggest_frustrations_with_claude/): permisos que nadie ve, límites por sorpresa y miedo al modo automático.
- Proveedores gratuitos: [límites de OpenRouter](https://openrouter.ai/docs/api_reference/limits), [modelos gratis de OpenRouter](https://openrouter.ai/collections/free-models) y [comparación de APIs gratuitas](https://openrouter.ai/blog/tutorials/free-llm-apis-compared/).
