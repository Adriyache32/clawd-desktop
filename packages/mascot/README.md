# @clawd/mascot

Clawd para Claude Code: la mascota de escritorio y su Centro de mando.

| Archivo | Qué hace |
|---|---|
| `claude-mascot.py` | La mascota (ventana transparente GTK 3 + cairo), burbujas de permiso, chat y atajos de CLI |
| `clawd/core.py` | Estado de sesiones, uso de 5 h y semanal con proyección, alertas, riesgo de comandos |
| `clawd/bridge.py` | Hooks y statusline de Claude Code; `install`, `uninstall`, `status`, `demo` |
| `clawd/ipc.py` | Socket Unix 0600 entre los hooks y la mascota |
| `clawd/agent.py` | Cola de tareas con `claude -p`, rama git propia, tope de gasto |
| `clawd/panel.py` | Centro de mando (Resumen, Sesiones, Agente, Actividad, Ajustes) |
| `clawd/notify.py` | Notificaciones y sonidos del escritorio |

## Uso directo

```bash
python3 claude-mascot.py            # mascota
python3 claude-mascot.py --panel    # Centro de mando
python3 claude-mascot.py install    # conectar Claude Code
python3 claude-mascot.py demo       # simular una sesión
```

Configuración en `~/.config/clawd/config.json`. Variables útiles: `CLAWD_SOCKET`, `CLAWD_CONFIG`, `CLAWD_DATA`, `CLAWD_CLAUDE` y `CLAUDE_CONFIG_DIR`. Las del chat (`MASCOT_*`) están en el [README principal](../../README.md#configuración).

## Tests

```bash
python3 -m unittest discover -s tests
```

No necesitan GTK. `tests/fake_claude.py` imita la salida stream-json de `claude -p`.
