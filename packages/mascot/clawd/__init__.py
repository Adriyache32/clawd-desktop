"""Clawd: compañero de escritorio para Claude Code.

Módulos:
- core:   estado de sesiones, límites de uso, alertas (sin dependencias, testeable)
- ipc:    socket Unix entre Claude Code (bridge) y la mascota
- bridge: comando para hooks y statusline de Claude Code
- agent:  cola de tareas que ejecuta `claude -p` como agente independiente
- guard:  Guardián (hook PreToolUse que bloquea o pregunta por comandos peligrosos)
- providers: proveedores de modelos gratuitos o locales y recomendación
- council: revisión por varios modelos con síntesis
- extensions: plugins, servidores MCP y skills de Claude Code
- onboarding: detección del equipo, configuración en un clic y tutorial
- panel:  Centro de mando GTK3
- panel_more: páginas del panel (Bienvenida, Tutorial, Revisión, Modelos, Extensiones, Guardián)
"""

__version__ = "6.3.5"
