# Cambios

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
