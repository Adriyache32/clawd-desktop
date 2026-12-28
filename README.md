# Clawd Desktop

**Clawd, la mascota de Claude Code, viva en tu escritorio Linux.** Flota sin fondo sobre tus ventanas, se sienta a teclear cuando trabajas, duerme cuando no usas el PC, se pone audífonos si suena música y conversa contigo con un modelo de IA **local** (Ollama), sin enviar nada a internet.

![Clawd](clawd-official.png)

> Clawd es un personaje de Anthropic. Este proyecto es un homenaje no oficial y no está afiliado ni respaldado por Anthropic.

## Por qué Clawd Desktop

- **Ligera de verdad:** un solo archivo Python de unos 20 KB. Usa ~8 MB de RAM en reposo y ~47 MB en el pico.
- **IA local y privada:** responde con Ollama. El modelo se carga solo mientras chateas y se descarga a los 30 segundos.
- **Cuida tu RAM sola:** si queda poca memoria libre, cambia a un modelo más chico o no carga ninguno.
- **Viva:** reacciona al cursor, al teclado, a la música y a la actividad de tu agente de código.
- **Útil:** abre apps, busca en el navegador, controla el volumen y, si tú se lo pides con `!`, le pasa la tarea a un agente de OpenCode.
- **Con voz opcional:** ElevenLabs, Piper (offline) o espeak-ng.

## Inicio rápido

```bash
git clone https://github.com/Adriyache32/clawd-desktop
cd clawd-desktop/packages/suite
./install.sh
```

El instalador es un menú de terminal y no necesita navegador. La opción **Instalar todo**:

1. Instala las dependencias del sistema con `pacman`, `apt` o `dnf`.
2. Instala Ollama si falta.
3. Recomienda un modelo según tu RAM y lo descarga.
4. Instala Clawd como servicio de usuario con arranque automático.
5. Opcional: levanta **LobeChat** en `http://localhost:3210`, una interfaz de chat conectada a tus modelos locales.

Solo la primera descarga (modelos y LobeChat) necesita internet. Después todo funciona offline.

¿Solo quieres probarla? Con las dependencias instaladas:

```bash
python3 packages/mascot/claude-mascot.py
```

## Requisitos

| Necesario | Opcional |
|---|---|
| Linux con X11 y compositor (en XFCE: `xfwm4` con composición activa) | `xprintidle` para dormir cuando no usas el PC |
| Python 3.11+ con PyGObject y pycairo | `playerctl` para detectar música |
| GTK 3 | ImageMagick o `scrot` para capturas |
| | Ollama para conversar (el instalador lo instala) |

## Uso

Escribe en la barra que aparece bajo Clawd:

| Escribes | Qué pasa |
|---|---|
| Cualquier pregunta | Responde el modelo local |
| `abre youtube`, `abre la terminal`, `abre archivos`, `abre spotify`, `abre la calculadora` | Abre la app que tengas instalada |
| `busca <tema>` | Busca en tu navegador predeterminado |
| `sube el volumen`, `baja el volumen` | Ajusta el volumen (PipeWire, PulseAudio o ALSA) |
| `captura` | Guarda una captura en tu carpeta de Imágenes |
| `bloquea` | Bloquea la sesión |
| `calla`, `habla` | Apaga o enciende la voz |
| `! <orden>` | Le pasa la orden al agente de OpenCode, que **sí puede modificar tu PC** |

Los comandos solo se activan cuando la frase **empieza** con el verbo, así que preguntas como "¿por qué se ve mal mi pantalla?" van al modelo y no disparan una acción.

Interacción: pasa el cursor para acariciarla, haz clic y arrastra para moverla, y clic derecho para cerrarla.

## Modelos

El instalador recomienda uno según tu RAM. Cualquier otro modelo de Ollama también sirve: elige **Otro** y escribe su nombre.

| Modelo | RAM en uso | Nivel |
|---|---|---|
| `qwen2.5:0.5b` | ~0.4 GB | ★☆☆☆☆ muy básico |
| `qwen2.5:1.5b` | ~1.0 GB | ★★☆☆☆ básico |
| `qwen3:1.7b` | ~1.4 GB | ★★☆☆☆ básico |
| `qwen2.5:3b` | ~2.0 GB | ★★★☆☆ aceptable |
| `qwen3:4b` | ~2.7 GB | ★★★☆☆ aceptable |
| `gemma3:4b` | ~3.3 GB | ★★★☆☆ multimodal |
| `llama3.1:8b` | ~4.7 GB | ★★★★☆ bueno |
| `deepseek-r1:8b` | ~5.0 GB | ★★★★☆ razona paso a paso |
| `qwen3:8b` | ~5.2 GB | ★★★★☆ de los mejores |
| `gemma3:12b` | ~8.1 GB | ★★★★★ muy capaz |
| `phi4:14b` | ~9.1 GB | ★★★★★ denso y listo |
| `qwen3:14b` | ~9.3 GB | ★★★★★ el más completo |
| `kimi-k3:cloud` | nube | ★★★★★ requiere `ollama signin` |
| `nvidia/nemotron-3-super-120b-a12b` | nube | ★★★★★ requiere clave de NVIDIA |
| `nvidia/nemotron-3-ultra-550b-a55b` | nube | ★★★★★ requiere clave de NVIDIA |

Para los modelos de NVIDIA, guarda tu clave en `~/.config/clawd/nvidia.key` (permisos 600) o define `MASCOT_NVIDIA_KEY`.

### Regulador de RAM

Antes de cada respuesta, Clawd mira la memoria libre:

| RAM libre | Qué hace |
|---|---|
| Más de 3 GB | Usa tu modelo, contexto 2048, lo libera a los 30 s |
| 1.6 a 3 GB | Baja a un modelo más chico, contexto 1024, lo libera a los 10 s |
| 0.7 a 1.6 GB | Usa el más pequeño (0.5b), contexto 512, lo libera al instante |
| Menos de 0.7 GB | No carga ningún modelo y te avisa en la burbuja |

### Consumo medido

| Recurso | Consumo |
|---|---|
| Código | 20 KB, un solo archivo |
| RAM de la mascota | ~8 MB en reposo, ~47 MB en el pico |
| RAM del modelo | 0.4 a 4.7 GB según el modelo, solo mientras chateas |
| Disco: dependencias | ~60 a 80 MB, suelen venir instaladas |
| Disco: Ollama | 38 MB |
| Disco: modelo | 0.4 GB (`0.5b`) a 4.7 GB (`7b`) |

Medido con `ps -o rss` en reposo y con el pico que reporta systemd (`Memory peak`) tras varias horas de uso.

## Voz

| Motor | Peso | Calidad | Cómo activarlo |
|---|---|---|---|
| ElevenLabs | nube | la mejor | clave en `~/.config/clawd/eleven.key` o `MASCOT_ELEVEN_KEY` |
| Piper | ~180 MB | natural, offline | `MASCOT_TTS=piper` |
| espeak-ng | ya instalado | robótica | respaldo automático |
| Pocket-TTS | ~2 GB | muy buena, clona voz | `pip install "pocket-tts[audio]"` |

Con `MASCOT_TTS=auto` usa ElevenLabs si hay clave, si no Piper, y si no espeak-ng.

## Configuración

Todo se ajusta con variables de entorno o en `~/.config/clawd/profile.env`. Los perfiles de [`packages/normal`](packages/normal) y [`packages/optimized`](packages/optimized) traen valores listos.

| Variable | Por defecto | Para qué |
|---|---|---|
| `MASCOT_OLLAMA_MODEL` | `qwen2.5:1.5b` | Modelo que usa |
| `MASCOT_API` | `auto` | `ollama`, `nvidia` o `auto` |
| `MASCOT_OLLAMA` | `http://localhost:11434` | Dirección de Ollama |
| `MASCOT_RAM_GUARD` | `on` | Regulador de RAM |
| `MASCOT_TTS` | `auto` | `auto`, `eleven`, `piper`, `pocket`, `espeak` u `off` |
| `MASCOT_USER_NAME` | tu nombre de usuario del sistema | Cómo te llama Clawd |
| `MASCOT_BROWSER`, `MASCOT_TERMINAL`, `MASCOT_FILES` | se detectan solos | Apps que abre |
| `MASCOT_OPENCODE`, `MASCOT_AGENT_MODEL` | `opencode` del PATH | Agente para las órdenes con `!` |

## Privacidad y seguridad

- Con un modelo local, tus conversaciones no salen de tu PC.
- El agente con acceso al sistema solo se usa cuando la orden empieza con `!`.
- El instalador web opcional escucha solo en `127.0.0.1`, exige un token por sesión y rechaza peticiones de otras webs.
- Las claves de NVIDIA y ElevenLabs se leen de archivos con permisos 600 o de variables de entorno, nunca del código.

## Estructura

| Paquete | Qué es |
|---|---|
| [`packages/mascot`](packages/mascot) | La mascota (Python, GTK 3, cairo) |
| [`packages/suite`](packages/suite) | Instalador de terminal, instalador web opcional y LobeChat |
| [`packages/normal`](packages/normal) | Perfil equilibrado: modelo decente y voz, sin recortes |
| [`packages/optimized`](packages/optimized) | Perfil para poca RAM: sin voz, el modelo se libera al instante |

Sprite pixel-art reconstruido en cairo a partir del de Claude Code. Estados: `idle`, `code`, `work`, `think`, `sleep`, `music` y `happy`.

## Contribuir

Los issues y pull requests son bienvenidos. Ver [CONTRIBUTORS.md](CONTRIBUTORS.md). Autor y mantenedor: **Adriyache32**.

## Licencia

[MIT](LICENSE).
