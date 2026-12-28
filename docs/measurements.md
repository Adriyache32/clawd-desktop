# Medidas de memoria (v6.2.0)

Máquina de prueba: Linux, 7.3 GB de RAM total (`MemTotal: 7462208 kB`), Ollama
local, `qwen2.5-coder:1.5b` (986 MB, Apache-2.0).

## Resultado

| Medida | Valor |
|---|---|
| RSS en reposo de `ollama` (servidor) | 93.5 MB |
| RSS del runner `llama-server` con el modelo cargado | 1120.8 MB |
| Tamaño que reporta `/api/ps` | 1170 MB |
| Respuesta (`Responde solo: OK`) | 3.87 s, 8 tokens |
| Modelo cargado tras 35 s de `keep_alive` 30s | ninguno |

El modelo se libera solo: Clawd manda `keep_alive: "30s"` al terminar la
respuesta, así que la RAM vuelve a estar disponible sin reiniciar Ollama.

## Cómo repetirlo

```bash
# 1. Descargar (pide confirmación explícita con --download)
clawd models --coder --download

# 2. Con Ollama arriba, medir el RSS del servidor y del runner
ps -eo pid,rss,comm | grep -E 'ollama|llama-server'

# 3. Hacer una respuesta real y dejar que Clawd aplique keep_alive corto
cd packages/mascot
python3 - <<'PY'
import time
from clawd import providers
t0 = time.time()
print(providers.chat("ollama", "qwen2.5-coder:1.5b",
                     [{"role": "user", "content": "Responde solo: OK"}],
                     max_tokens=8, timeout=120))
print("segundos:", round(time.time() - t0, 2))
PY

# 4. Confirmar que sigue cargado justo después
curl -s http://localhost:11434/api/ps
ps -eo pid,rss,comm | grep -E 'ollama|llama-server'

# 5. Esperar 35 s y confirmar que se descargó
sleep 35
curl -s http://localhost:11434/api/ps
```

## Límite conocido

La elección usa `MemAvailable` de `/proc/meminfo`, no la RAM total. Con dos
navegadores abiertos y 2 GB libres, Clawd elige `1.5b`; `7b` solo entra si hay
5.5 GB libres o más. `qwen2.5-coder:3b` no se ofrece porque su licencia es de
investigación, no comercial.
