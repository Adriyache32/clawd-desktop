"""Cerebros de Clawd: modelos locales, gratuitos en la nube y de pago.

Todos los proveedores hablan el formato OpenAI (`/chat/completions`), así que un
solo cliente sirve para Ollama, Google AI Studio, Groq, OpenRouter, NVIDIA,
Cerebras, Mistral, Cohere, Z.ai y Pollinations (sin clave).

Cero configuración:
- detecta Ollama y sus modelos instalados;
- lee claves de variables de entorno que ya tengas (GEMINI_API_KEY, GROQ_API_KEY...)
  o de ~/.config/clawd/keys.json (permisos 600);
- consulta en vivo qué modelos ofrece cada proveedor (las listas gratuitas cambian
  cada mes) y guarda el resultado en caché;
- recomienda el mejor modelo disponible y, si falla (límite gratuito, red),
  pasa al siguiente sin que tengas que hacer nada.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_DIR = Path(os.environ.get("CLAWD_CONFIG", Path.home() / ".config" / "clawd" / "config.json")).parent
KEYS = CONFIG_DIR / "keys.json"
CACHE = Path(os.environ.get("CLAWD_CACHE", Path.home() / ".cache" / "clawd"))
OLLAMA = os.environ.get("MASCOT_OLLAMA", "http://localhost:11434")
NOT_CHAT = re.compile(r"embed|whisper|tts|speech|transcri|guard|rerank|moderation|image|imagen|veo|audio|ocr|"
                      r"live|realtime|search-preview|aqa|learnlm|computer-use|safety|reward|parse|vision-only|"
                      r"-native-|clip|bge|e5-|nomic|retriev", re.I)


@dataclass
class Provider:
    id: str
    name: str
    base: str
    env: tuple = ()
    signup: str = ""
    free: str = ""
    privacy: str = "nube"
    quality: int = 60                 # calidad base para recomendar (0-100)
    prefer: tuple = ()                # regex de modelos preferidos, en orden
    needs_key: bool = True
    only_free: bool = False           # OpenRouter: solo modelos :free
    chat_url: str = ""                # si el endpoint de chat no es base + /chat/completions
    models_url: str = ""
    fixed: tuple = ()                 # modelos conocidos si /models no responde
    extra_headers: dict = field(default_factory=dict)

    @property
    def local(self) -> bool:
        return self.id == "ollama"


PROVIDERS: dict[str, Provider] = {p.id: p for p in [
    Provider("ollama", "Ollama (en tu PC)", f"{OLLAMA}/v1", signup="https://ollama.com/download",
             free="Gratis e ilimitado, corre en tu equipo", privacy="local", quality=50, needs_key=False),
    Provider("gemini", "Google AI Studio", "https://generativelanguage.googleapis.com/v1beta/openai",
             env=("GEMINI_API_KEY", "GOOGLE_API_KEY"), signup="https://aistudio.google.com/apikey",
             free="Gratis sin tarjeta, con límites por minuto y por día", quality=90,
             prefer=(r"gemini-[\d.]+-pro$", r"gemini-[\d.]+-flash$", r"gemini-[\d.]+-flash(?!.*lite)", r"flash-lite", r"gemma")),
    Provider("groq", "Groq", "https://api.groq.com/openai/v1", env=("GROQ_API_KEY",),
             signup="https://console.groq.com/keys", free="Gratis sin tarjeta, respuestas muy rápidas", quality=84,
             prefer=(r"gpt-oss-120b", r"kimi", r"qwen3", r"llama-3\.3-70b", r"gpt-oss-20b", r"llama")),
    Provider("openrouter", "OpenRouter (modelos :free)", "https://openrouter.ai/api/v1", env=("OPENROUTER_API_KEY",),
             signup="https://openrouter.ai/keys", free="Más de 10 modelos gratis; 50 pedidos al día", quality=80,
             prefer=(r"glm-5", r"nemotron-3-ultra", r"gemma-4-31b", r"qwen", r"deepseek", r"nemotron", r"gemma"),
             only_free=True, models_url="https://openrouter.ai/api/v1/models",
             extra_headers={"HTTP-Referer": "https://github.com/Adriyache32/clawd-desktop", "X-Title": "Clawd Desktop"}),
    Provider("cerebras", "Cerebras", "https://api.cerebras.ai/v1", env=("CEREBRAS_API_KEY",),
             signup="https://cloud.cerebras.ai", free="Prueba gratuita, muy rápida", quality=84,
             prefer=(r"gpt-oss-120b", r"qwen-3", r"llama-3\.3-70b", r"llama")),
    Provider("nvidia", "NVIDIA NIM", "https://integrate.api.nvidia.com/v1", env=("NVIDIA_API_KEY", "MASCOT_NVIDIA_KEY"),
             signup="https://build.nvidia.com", free="Gratis para prototipos", quality=82,
             prefer=(r"nemotron-3-ultra", r"nemotron-3-super", r"kimi-k", r"deepseek-v", r"qwen3", r"llama-3\.3-70b"),
             fixed=("nvidia/nemotron-3-super-120b-a12b",)),
    Provider("mistral", "Mistral", "https://api.mistral.ai/v1", env=("MISTRAL_API_KEY",),
             signup="https://console.mistral.ai/api-keys", free="Plan Experiment gratuito (según cuenta)", quality=74,
             prefer=(r"mistral-medium-latest", r"mistral-small-latest", r"codestral-latest", r"mistral-large")),
    Provider("cohere", "Cohere", "https://api.cohere.ai/compatibility/v1", env=("COHERE_API_KEY", "CO_API_KEY"),
             signup="https://dashboard.cohere.com/api-keys", free="Clave de prueba: 1.000 pedidos al mes, uso no comercial",
             quality=66, prefer=(r"command-a(?!.*vision)", r"command-r-plus", r"command"), fixed=("command-a-03-2025",)),
    Provider("zai", "Z.ai (GLM)", "https://api.z.ai/api/paas/v4", env=("ZAI_API_KEY", "ZHIPU_API_KEY"),
             signup="https://z.ai/manage-apikey/apikey-list", free="Modelos GLM Flash gratis", quality=74,
             prefer=(r"glm-[\d.]+-flash", r"glm"), fixed=("glm-4.7-flash",)),
    Provider("pollinations", "Pollinations (sin clave)", "https://text.pollinations.ai/openai",
             env=("POLLINATIONS_API_KEY",), signup="https://enter.pollinations.ai",
             free="Gratis y sin cuenta: 1 respuesta cada 45 s (más con clave)", quality=55, needs_key=False,
             chat_url="https://text.pollinations.ai/openai", models_url="https://text.pollinations.ai/models",
             prefer=(r"^openai", r"mistral"), fixed=("openai",)),
    Provider("claude", "Claude (tu Claude Code)", "", signup="https://claude.com/claude-code",
             free="Usa tu suscripción de Claude Code (gasta de tu límite)", quality=95, needs_key=False,
             prefer=(r"sonnet", r"haiku", r"opus"), fixed=("haiku", "sonnet", "opus")),
]}

# Modelos de Ollama recomendados según la RAM total (GB), del más capaz al más liviano.
OLLAMA_PICKS = [
    (24, "qwen3:14b", "el más completo para 24 GB o más"),
    (16, "gemma3:12b", "muy capaz con 16 GB"),
    (12, "qwen3:8b", "de los mejores en 8 a 12 GB"),
    (8, "llama3.1:8b", "bueno y probado con 8 GB"),
    (6, "qwen3:4b", "equilibrado para 6 GB"),
    (4, "qwen2.5:3b", "aceptable con 4 GB"),
    (0, "qwen2.5:1.5b", "liviano para equipos chicos"),
]

# Modelos para programar. Se elige por RAM libre, no por RAM total: el equipo
# tiene que poder cargar el modelo sin quedarse sin memoria. El 3b de
# qwen2.5-coder queda fuera a propósito: su licencia es solo de investigación.
CODER_MODELS = [
    {"model": "qwen2.5-coder:0.5b", "size_mb": 397, "license": "Apache-2.0", "min_free_gb": 0.0},
    {"model": "qwen2.5-coder:1.5b", "size_mb": 986, "license": "Apache-2.0", "min_free_gb": 1.6},
    {"model": "qwen2.5-coder:7b", "size_mb": 4685, "license": "Apache-2.0", "min_free_gb": 5.5},
]


# --------------------------------------------------------------------------- claves

def load_keys() -> dict:
    try:
        data = json.loads(KEYS.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_key(provider: str, key: str | None) -> None:
    keys = load_keys()
    if key:
        keys[provider] = key.strip()
    else:
        keys.pop(provider, None)
    KEYS.parent.mkdir(parents=True, exist_ok=True)
    tmp = KEYS.with_suffix(".tmp")
    tmp.write_text(json.dumps(keys, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(KEYS)
    _models_cache.pop(provider, None)


def key_for(provider: str) -> str:
    p = PROVIDERS.get(provider)
    if not p:
        return ""
    stored = load_keys().get(provider, "")
    if stored:
        return stored
    for var in p.env:
        if os.environ.get(var, "").strip():
            return os.environ[var].strip()
    if provider == "nvidia":
        legacy = CONFIG_DIR / "nvidia.key"
        if legacy.exists():
            lines = [ln.strip() for ln in legacy.read_text().splitlines() if ln.strip()]
            return lines[0] if lines else ""
    return ""


def key_source(provider: str) -> str:
    if load_keys().get(provider):
        return "guardada en Clawd"
    p = PROVIDERS.get(provider)
    for var in (p.env if p else ()):
        if os.environ.get(var, "").strip():
            return f"variable {var}"
    return ""


# --------------------------------------------------------------------------- HTTP

class ProviderError(Exception):
    pass


def _friendly(provider: str, exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        code = exc.code
        try:
            body = exc.read().decode(errors="ignore")[:400]
        except Exception:  # noqa: BLE001
            body = ""
        if "FREE_LIMIT" in body or "every 45 seconds" in body:
            return "límite gratis sin clave: 1 respuesta cada 45 s"
        if code in (401, 403):
            return "la clave no es válida o no tiene permiso"
        if code == 429:
            return "se acabó el cupo gratuito por ahora"
        if code == 404:
            return "ese modelo ya no existe"
        if code == 402:
            return "requiere saldo"
        return f"error HTTP {code}"
    if isinstance(exc, urllib.error.URLError):
        return "no responde (¿sin internet o apagado?)" if provider != "ollama" else "Ollama no está corriendo"
    if isinstance(exc, TimeoutError):
        return "tardó demasiado"
    return type(exc).__name__


def _request(url: str, body: dict | None, key: str = "", headers: dict | None = None, timeout: float = 60) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    h = {"Content-Type": "application/json", "User-Agent": "clawd-desktop"}
    if key:
        h["Authorization"] = f"Bearer {key}"
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


# --------------------------------------------------------------------------- modelos

_models_cache: dict[str, tuple[float, list]] = {}


def ollama_models(timeout: float = 2) -> list[str]:
    try:
        with urllib.request.urlopen(f"{OLLAMA}/api/tags", timeout=timeout) as r:
            return [m["name"] for m in json.load(r).get("models", [])]
    except Exception:  # noqa: BLE001
        return []


def claude_available() -> bool:
    return bool(os.environ.get("CLAWD_CLAUDE") or shutil.which("claude"))


def list_models(provider: str, refresh: bool = False, timeout: float = 8) -> list[str]:
    """Modelos de chat que ofrece el proveedor ahora mismo (con caché de 6 h)."""
    p = PROVIDERS[provider]
    if provider == "ollama":
        return ollama_models()
    if provider == "claude":
        return list(p.fixed) if claude_available() else []
    now = time.time()
    hit = _models_cache.get(provider)
    if hit and not refresh and now - hit[0] < 6 * 3600:
        return hit[1]
    disk = CACHE / f"models-{provider}.json"
    if not refresh and not hit:
        try:
            cached = json.loads(disk.read_text())
            if now - cached["at"] < 6 * 3600 and cached["models"]:
                _models_cache[provider] = (cached["at"], cached["models"])
                return cached["models"]
        except (OSError, ValueError, KeyError):
            pass
    key = key_for(provider)
    if p.needs_key and not key and not p.only_free:
        return list(p.fixed)
    try:
        raw = _request(p.models_url or f"{p.base}/models", None, key if p.needs_key else "", p.extra_headers, timeout)
        items = raw.get("data", raw) if isinstance(raw, dict) else raw
        models = []
        for m in items or []:
            mid = (m.get("id") or m.get("name") or "") if isinstance(m, dict) else str(m)
            mid = mid.removeprefix("models/")
            if not mid or NOT_CHAT.search(mid):
                continue
            if p.only_free and not mid.endswith(":free"):
                continue
            if provider == "pollinations" and isinstance(m, dict) and m.get("tier") not in (None, "anonymous"):
                continue
            models.append(mid)
    except Exception:  # noqa: BLE001
        models = list(p.fixed)
    models = models or list(p.fixed)
    _models_cache[provider] = (now, models)
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        disk.write_text(json.dumps({"at": now, "models": models}))
    except OSError:
        pass
    return models


def _version_key(model: str) -> tuple:
    nums = [int(n) for n in re.findall(r"\d+", model)[:4]]
    return tuple(nums) + (0,) * (4 - len(nums))


def best_model(provider: str, models: list[str] | None = None) -> str:
    p = PROVIDERS[provider]
    models = list_models(provider) if models is None else models
    if not models:
        return ""
    for pattern in p.prefer:
        hits = [m for m in models if re.search(pattern, m, re.I)]
        if hits:
            return sorted(hits, key=_version_key, reverse=True)[0]
    return models[0]


def ollama_size_b(model: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)b\b", model.lower())
    return float(m.group(1)) if m else 3.0


def total_ram_gb() -> float:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemTotal"):
                return int(line.split()[1]) / 1048576
    except OSError:
        pass
    return 8.0


def available_ram_gb() -> float:
    try:
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable"):
                return int(line.split()[1]) / 1048576
    except OSError:
        pass
    return total_ram_gb()


def ollama_pick(ram_gb: float | None = None) -> tuple[str, str]:
    ram = total_ram_gb() if ram_gb is None else ram_gb
    for need, model, why in OLLAMA_PICKS:
        if ram >= need:
            return model, why
    return OLLAMA_PICKS[-1][1], OLLAMA_PICKS[-1][2]


def coder_pick(free_gb: float | None = None) -> dict:
    """Modelo coder que cabe en la RAM disponible ahora mismo."""
    free = available_ram_gb() if free_gb is None else free_gb
    chosen = CODER_MODELS[0]
    for item in CODER_MODELS:
        if free >= item["min_free_gb"]:
            chosen = item
    return dict(chosen)


def coder_plan(free_gb: float | None = None, installed: list[str] | None = None) -> dict:
    info = coder_pick(free_gb)
    have = ollama_models() if installed is None else installed
    info["installed"] = info["model"] in have
    info["free_gb"] = round(available_ram_gb() if free_gb is None else free_gb, 1)
    return info


def coder_announcement(spec: dict) -> str:
    return (f"Modelo para programar: {spec['model']}\n"
            f"  Tamaño: {spec.get('size_mb', 0)} MB\n"
            f"  Licencia: {spec.get('license', 'desconocida')}\n"
            "  Origen: Ollama, local y sin cuenta")


def _pull_request(model: str) -> dict:
    body = json.dumps({"model": model, "stream": False}).encode()
    req = urllib.request.Request(f"{OLLAMA}/api/pull", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.load(r)


def ollama_pull(model: str) -> tuple[bool, str]:
    try:
        raw = _pull_request(model)
    except Exception as exc:  # noqa: BLE001
        return False, _friendly("ollama", exc)
    if isinstance(raw, dict) and raw.get("error"):
        return False, str(raw["error"])
    return True, f"{model} descargado."


def download_coder(model: str, progress=None) -> tuple[bool, str]:
    spec = next((c for c in CODER_MODELS if c["model"] == model), None)
    if not spec:
        return False, f"Modelo coder desconocido: {model}"
    say = progress or (lambda _m: None)
    say(coder_announcement(spec))
    say(f"Descargando {model}…")
    return ollama_pull(model)


def release_ollama(model: str, keep_alive: str = "30s") -> None:
    """Deja el modelo con un keep_alive corto para que libere RAM pronto."""
    try:
        _request(f"{OLLAMA}/api/generate", {"model": model, "prompt": "", "keep_alive": keep_alive}, timeout=10)
    except Exception:  # noqa: BLE001
        pass


def usable(provider: str) -> bool:
    p = PROVIDERS[provider]
    if provider == "ollama":
        return bool(ollama_models())
    if provider == "claude":
        return claude_available()
    return (not p.needs_key) or bool(key_for(provider))


def recommend(prefer_local: bool = True, include_claude: bool = False, limit: int = 8) -> list[dict]:
    """Ranking de cerebros listos para usar, del mejor al peor, con el motivo en español."""
    out = []
    ids = [pid for pid in PROVIDERS if include_claude or pid != "claude"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        ready = dict(zip(ids, pool.map(usable, ids)))
    for pid in ids:
        if not ready[pid]:
            continue
        p = PROVIDERS[pid]
        if pid == "ollama":
            for m in ollama_models():
                if NOT_CHAT.search(m):
                    continue
                size = ollama_size_b(m)
                q = 40 if size < 2 else 55 if size < 5 else 68 if size < 10 else 78
                score = q + (25 if prefer_local else 0)
                out.append({"provider": pid, "model": m, "score": score, "private": True,
                            "reason": f"Corre en tu PC ({size:g}B): privado y sin límites"})
            continue
        model = best_model(pid)
        if not model:
            continue
        out.append({"provider": pid, "model": model, "score": p.quality, "private": False,
                    "reason": f"{p.name}: {p.free}"})
    out.sort(key=lambda d: -d["score"])
    return out[:limit]


def suggestions() -> list[dict]:
    """Proveedores gratuitos que aún no configuraste, ordenados por lo que más mejoran a Clawd."""
    out = []
    for pid in ("gemini", "groq", "openrouter", "cerebras", "nvidia", "zai", "mistral", "cohere"):
        if not key_for(pid):
            p = PROVIDERS[pid]
            out.append({"provider": pid, "name": p.name, "signup": p.signup, "free": p.free, "quality": p.quality})
    if not ollama_models():
        model, why = ollama_pick()
        out.append({"provider": "ollama", "name": "Ollama (en tu PC)", "signup": PROVIDERS["ollama"].signup,
                    "free": f"Privado y sin internet. Para tu RAM: {model} ({why})", "quality": 60})
    return out


# --------------------------------------------------------------------------- chat

def chat(provider: str, model: str, messages: list, max_tokens: int = 400, temperature: float = 0.7,
         timeout: float = 90) -> str:
    """Una respuesta del modelo. Lanza ProviderError con un motivo legible si falla."""
    p = PROVIDERS.get(provider)
    if not p:
        raise ProviderError(f"proveedor desconocido: {provider}")
    if provider == "claude":
        return _claude_chat(model, messages, timeout)
    key = key_for(provider)
    if p.needs_key and not key:
        raise ProviderError(f"falta la clave de {p.name}")
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature, "stream": False}
    try:
        raw = _request(p.chat_url or f"{p.base}/chat/completions", body, key, p.extra_headers, timeout)
        msg = (raw.get("choices") or [{}])[0].get("message") or {}
        text = (msg.get("content") or "").strip()
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        if not text:
            raise ProviderError("respuesta vacía")
        if provider == "ollama":
            release_ollama(model)
        return text
    except ProviderError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise ProviderError(_friendly(provider, exc)) from exc


def _claude_chat(model: str, messages: list, timeout: float) -> str:
    exe = os.environ.get("CLAWD_CLAUDE") or shutil.which("claude")
    if not exe:
        raise ProviderError("no encontré Claude Code")
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    convo = "\n\n".join(f"{'Usuario' if m['role'] == 'user' else 'Asistente'}: {m['content']}"
                        for m in messages if m["role"] != "system")
    cmd = [exe, "-p", convo, "--output-format", "json", "--tools", "", "--no-session-persistence",
           "--model", model or "haiku"]
    if system:
        cmd += ["--append-system-prompt", system]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        data = json.loads(res.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError) as exc:
        raise ProviderError(_friendly("claude", exc)) from exc
    if data.get("is_error") or not data.get("result"):
        raise ProviderError(str(data.get("result") or "Claude no respondió")[:120])
    return str(data["result"]).strip()


def chat_auto(messages: list, chain: list[dict], max_tokens: int = 400, timeout: float = 90) -> tuple[str, dict]:
    """Prueba la cadena de cerebros en orden hasta que uno responda. Devuelve (texto, cerebro usado)."""
    errors = []
    for brain in chain:
        try:
            return chat(brain["provider"], brain["model"], messages, max_tokens=max_tokens, timeout=timeout), brain
        except ProviderError as exc:
            errors.append(f"{PROVIDERS[brain['provider']].name}: {exc}")
    raise ProviderError("; ".join(errors) or "no hay ningún modelo disponible")


def label(brain: dict | None) -> str:
    if not brain:
        return "sin modelo"
    p = PROVIDERS.get(brain.get("provider", ""))
    return f"{brain.get('model', '')} · {p.name if p else brain.get('provider')}"


def test(provider: str, model: str | None = None) -> tuple[bool, str]:
    model = model or best_model(provider)
    if not model:
        return False, "no encontré modelos"
    try:
        t0 = time.time()
        reply = chat(provider, model, [{"role": "user", "content": "Responde solo: OK"}], max_tokens=8, timeout=40)
        return True, f"{model} respondió en {time.time() - t0:.1f}s ({reply[:20]})"
    except ProviderError as exc:
        return False, str(exc)
