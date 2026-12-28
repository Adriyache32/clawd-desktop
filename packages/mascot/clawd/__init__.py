"""Clawd: compañero de escritorio para Claude Code.

Módulos:
- core:   estado de sesiones, límites de uso, alertas (sin dependencias, testeable)
- ipc:    socket Unix entre Claude Code (bridge) y la mascota
- bridge: comando para hooks y statusline de Claude Code
- agent:  cola de tareas que ejecuta `claude -p` como agente independiente
- panel:  Centro de mando GTK3
"""

__version__ = "4.0.0"
