# Comparación honesta

Última revisión: v6.4.0 (2026-12-28). Los datos de otros proyectos cambian;
revisa siempre su README y sus releases.

## Clawd Desktop vs Clawd on Desk

| Capacidad | Clawd Desktop 6.4.0 | Clawd on Desk | Lectura honesta |
|---|---|---|---|
| Qué es | Copiloto de escritorio en Python + GTK3 | Mascota de escritorio en Electron | Enfoques distintos: uno liviano y de línea de comandos, el otro una app multiplataforma completa |
| Plataformas | Linux (X11 y XWayland) | Windows, macOS y Linux; además Remote SSH y WSL | Ellos cubren mucho más terreno |
| Agentes | Claude Code completo; OpenCode y Codex en lectura, trabajo activo y extensiones | Más de 20 agentes, cada uno con su nivel de soporte | Ellos tienen mucha más integración por agente |
| Permisos | Burbuja Permitir / Siempre / Denegar para Claude Code; Guardián con niveles y bloqueo de comandos | Burbuja de permisos, atajo global y auto-aprobación para varios agentes | Empatamos en Claude Code; ellos tienen más agentes y automatización |
| Remoto y móvil | No | Telegram, Feishu/Lark, Slack y PWA de solo lectura | Nos falta; no está en la hoja de ruta actual |
| Temas e idiomas | Un personaje propio; documentación y skills en español | Temas, importación de mascotas y UI en 7 idiomas | Ellos tienen más personalización |
| Extensiones | MCP, plugins y skills por agente; respaldos y verificación SHA-256; manifiesto de plugin solo de datos | Ecosistema propio de integraciones y temas | Aquí Clawd Desktop aporta gestión verificable de extensiones, no solo temas |
| Varios modelos | Revisión con varios proveedores gratuitos y síntesis; modelo local elegido por RAM libre | No es el foco principal | Clawd Desktop integra modelos gratuitos y locales en el flujo de trabajo |
| Modelo local para programar | `qwen2.5-coder:1.5b` por RAM libre, descarga anunciada y `keep_alive` corto | Depende de integraciones externas | Medido y reproducible en `docs/measurements.md` |
| Instalación | Un comando (`get.sh`) y `.deb` reproducible | Instaladores para Windows/macOS, `.AppImage` y `.deb` con APT | Ellos tienen paquetes más maduros y actualizaciones dentro de la app |
| Licencia | Código MIT; personaje de Anthropic fuera del MIT (`NOTICE`) | Código AGPL-3.0; arte con derechos reservados | Son licencias distintas: revisa qué te sirve para tu uso |
| Tamaño y recursos | Python estándar + GTK3, sin Electron | Electron y Node | Nuestro consumo base es menor, a cambio de menos plataformas |
| Madurez | 6 releases en este repo | 46 releases y comunidad grande | Ellos van muchísimo más adelante |

Lo que **no** tenemos y Clawd on Desk sí: aprobación remota desde el móvil,
Slack/Telegram/Feishu, PWA, más de 20 agentes, temas, 7 idiomas, Windows y
macOS, actualizaciones dentro de la app y un historial de releases mucho más
largo.

## Alternativas sin mascota

| Herramienta | Qué resuelve | Qué no hace Clawd Desktop |
|---|---|---|
| Claude Code solo | Programa, pide permisos en la terminal y avisa al terminar | No tienes que mirar la terminal: la burbuja y el Guardián viven encima del escritorio |
| OpenCode / Codex | Agentes de código con su propia interfaz | Clawd no reemplaza su TUI; los detecta y les instala extensiones o skills |
| Aider u otros agentes | Edición de código desde terminal | No hay mascota ni panel de sesiones unificado |
| Gestores de MCP | Configuran servidores MCP en un cliente | Clawd además respalda, revierte, instala skills y verifica hashes |

## Qué nos gustaría mejorar

1. Wayland nativo con `gtk-layer-shell` para posicionar la ventana sin XWayland.
2. Más agentes con estado en vivo y permisos, no solo lectura.
3. Aprobación remota si hay demanda real y sin exponer puertos a Internet.
4. Empaquetado `.AppImage` además del `.deb`.

Si algo de esta tabla está desactualizado, abre un issue con la fuente y la
fecha: se corrige.
