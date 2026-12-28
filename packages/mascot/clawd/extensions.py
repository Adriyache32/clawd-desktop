"""Extensiones de Claude Code desde Clawd: plugins, servidores MCP y skills.

Todo pasa por las herramientas oficiales (`claude plugin`, `claude mcp`) o por
las carpetas que Claude Code ya lee (~/.claude/skills), así que lo que instales
aquí funciona igual en la terminal, en el IDE y en las tareas del agente.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUNDLED_SKILLS = HERE.parent / "skills"
CACHE = Path(os.environ.get("CLAWD_CACHE", Path.home() / ".cache" / "clawd"))
MARKET = "anthropic-plugin-directory"


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def claude_json() -> Path:
    """Donde Claude Code guarda los MCP de alcance usuario."""
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".claude.json"
    return Path.home() / ".claude.json"


def claude_exe() -> str:
    return os.environ.get("CLAWD_CLAUDE") or shutil.which("claude") or ""


def _run(args: list[str], timeout: float = 180) -> tuple[bool, str]:
    exe = claude_exe()
    if not exe:
        return False, "No encontré Claude Code (comando claude)."
    try:
        res = subprocess.run([exe, *args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"{type(exc).__name__}: {exc}"
    out = re.sub(r"\x1b\[[0-9;]*m", "", (res.stdout or "") + (res.stderr or "")).strip()
    return res.returncode == 0, out[-600:]


# --------------------------------------------------------------------------- plugins

# Selección curada para equipos de desarrollo. Las ids se validan contra el catálogo en vivo.
RECOMMENDED = [
    ("superpowers", "Esencial", "Habilidades probadas: TDD, depuración sistemática, planificar antes de codificar."),
    ("context7", "Esencial", "Documentación actualizada de cualquier librería, sin alucinar APIs viejas."),
    ("claude-md-management", "Esencial", "Mantiene tu CLAUDE.md al día con lo que aprende cada sesión."),
    ("commit-commands", "Esencial", "Commits, push y PR con un comando y buenos mensajes."),
    ("feature-dev", "Equipo", "Flujo completo de funcionalidades con agentes que exploran, diseñan y revisan."),
    ("pr-review-toolkit", "Equipo", "Agentes revisores de PR: tests, errores, tipos y comentarios."),
    ("code-review-anthropics", "Equipo", "Revisión automática de PR con varios agentes y nivel de confianza."),
    ("github", "Equipo", "Servidor MCP oficial de GitHub: issues, PR y repos desde Claude."),
    ("security-guidance", "Seguridad", "Avisos de seguridad mientras Claude edita código."),
    ("claude-security-plugin", "Seguridad", "Equipo de agentes que busca y corrige vulnerabilidades."),
    ("playwright", "Web", "Controla un navegador real para probar tu app de punta a punta."),
    ("frontend-design", "Web", "Interfaces con mejor diseño y UX, no genéricas."),
    ("typescript-lsp", "Lenguajes", "Inteligencia de código TypeScript/JavaScript con servidor de lenguaje."),
    ("pyright-lsp", "Lenguajes", "Tipos y navegación de Python con Pyright."),
    ("code-simplifier", "Calidad", "Simplifica y ordena código sin cambiar lo que hace."),
    ("skill-creator", "Calidad", "Crea y mide tus propias skills."),
]
PACKS = {
    "esencial": ("Esencial", ["superpowers", "context7", "claude-md-management", "commit-commands"]),
    "equipo": ("Equipo", ["feature-dev", "pr-review-toolkit", "github"]),
    "seguridad": ("Seguridad", ["security-guidance"]),
    "web": ("Web", ["playwright", "frontend-design"]),
    "super": ("Modo autónomo", ["superpowers", "context7", "feature-dev", "pr-review-toolkit", "security-guidance",
                              "claude-md-management"]),
}


def installed_plugins() -> list[dict]:
    ok, out = _run(["plugin", "list", "--json"], timeout=60)
    if not ok:
        return []
    try:
        data = json.loads(out[out.find("["):]) if "[" in out else []
    except ValueError:
        return []
    return [{"id": p.get("id", ""), "name": p.get("id", "").split("@")[0], "enabled": p.get("enabled", True),
             "version": p.get("version", ""), "mcp": sorted((p.get("mcpServers") or {}).keys())} for p in data]


def catalog(refresh: bool = False) -> list[dict]:
    """Catálogo completo del directorio de plugins (caché de 24 h)."""
    disk = CACHE / "plugins.json"
    if not refresh:
        try:
            cached = json.loads(disk.read_text())
            if time.time() - cached["at"] < 86400 and cached["items"]:
                return cached["items"]
        except (OSError, ValueError, KeyError):
            pass
    exe = claude_exe()
    if not exe:
        return []
    try:
        res = subprocess.run([exe, "plugin", "list", "--available", "--json"], capture_output=True, text=True,
                             timeout=90, stdin=subprocess.DEVNULL)
        data = json.loads(res.stdout or "{}")
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return []
    items = [{"id": p.get("pluginId", ""), "name": p.get("name", ""), "description": p.get("description", "") or ""}
             for p in data.get("available", []) if p.get("pluginId")]
    try:
        CACHE.mkdir(parents=True, exist_ok=True)
        disk.write_text(json.dumps({"at": time.time(), "items": items}))
    except OSError:
        pass
    return items


def plugin_id(name: str) -> str:
    return name if "@" in name else f"{name}@{MARKET}"


def install_plugin(name: str) -> tuple[bool, str]:
    return _run(["plugin", "install", plugin_id(name)])


def uninstall_plugin(name: str) -> tuple[bool, str]:
    return _run(["plugin", "uninstall", plugin_id(name)], timeout=60)


def set_plugin_enabled(name: str, on: bool) -> tuple[bool, str]:
    return _run(["plugin", "enable" if on else "disable", plugin_id(name)], timeout=60)


def install_pack(pack: str, progress=None) -> list[tuple[str, bool, str]]:
    names = PACKS[pack][1]
    have = {p["name"] for p in installed_plugins()}
    out = []
    for n in names:
        if n in have:
            out.append((n, True, "ya estaba"))
            continue
        if progress:
            progress(n)
        ok, msg = install_plugin(n)
        out.append((n, ok, msg.splitlines()[-1] if msg else ""))
    return out


# --------------------------------------------------------------------------- MCP

# Servidores MCP útiles que no vienen ya como plugin. `needs` = programa requerido.
MCP_CATALOG = [
    {"name": "sequential-thinking", "title": "Pensamiento paso a paso",
     "desc": "Herramienta para que Claude descomponga problemas difíciles antes de actuar.",
     "cmd": ["npx", "-y", "@modelcontextprotocol/server-sequential-thinking"], "needs": "npx"},
    {"name": "memory", "title": "Memoria persistente",
     "desc": "Grafo de conocimiento local: Claude recuerda decisiones entre sesiones.",
     "cmd": ["npx", "-y", "@modelcontextprotocol/server-memory"], "needs": "npx"},
    {"name": "fetch", "title": "Leer páginas web",
     "desc": "Descarga páginas y las convierte a Markdown para Claude.",
     "cmd": ["uvx", "mcp-server-fetch"], "needs": "uvx"},
    {"name": "git", "title": "Git avanzado",
     "desc": "Historial, blame y búsquedas de git como herramientas estructuradas.",
     "cmd": ["uvx", "mcp-server-git"], "needs": "uvx"},
    {"name": "time", "title": "Fecha y zonas horarias",
     "desc": "Hora actual y conversiones de zona horaria exactas.",
     "cmd": ["uvx", "mcp-server-time"], "needs": "uvx"},
]


def mcp_servers() -> dict:
    try:
        data = json.loads(claude_json().read_text())
    except (OSError, ValueError):
        return {}
    return data.get("mcpServers") or {}


def add_mcp(name: str, command_or_url: str | list, env: dict | None = None, headers: dict | None = None) -> tuple[bool, str]:
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", name or ""):
        return False, "Nombre no válido: usa letras, números, guiones o puntos."
    args = ["mcp", "add", "-s", "user"]
    if isinstance(command_or_url, str) and re.match(r"https?://", command_or_url):
        args += ["--transport", "http"]
        for k, v in (headers or {}).items():
            args += ["-H", f"{k}: {v}"]
        args += [name, command_or_url]
    else:
        cmd = command_or_url.split() if isinstance(command_or_url, str) else list(command_or_url)
        if not cmd:
            return False, "Falta el comando."
        for k, v in (env or {}).items():
            args += ["-e", f"{k}={v}"]
        args += [name, "--", *cmd]
    return _run(args, timeout=60)


def add_mcp_from_catalog(name: str) -> tuple[bool, str]:
    item = next((m for m in MCP_CATALOG if m["name"] == name), None)
    if not item:
        return False, "No está en el catálogo."
    if item.get("needs") and not shutil.which(item["needs"]):
        hint = "Instala Node.js" if item["needs"] == "npx" else "Instala uv (pipx install uv)"
        return False, f"Necesita {item['needs']}. {hint}."
    return add_mcp(item["name"], item["cmd"])


def remove_mcp(name: str) -> tuple[bool, str]:
    return _run(["mcp", "remove", "-s", "user", name], timeout=60)


# --------------------------------------------------------------------------- skills

def _frontmatter(text: str) -> dict:
    m = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip().strip("\"'")
    return out


def _skill_info(path: Path, origin: str) -> dict:
    try:
        meta = _frontmatter((path / "SKILL.md").read_text(errors="ignore"))
    except OSError:
        meta = {}
    return {"name": meta.get("name") or path.name, "dir": path.name, "description": meta.get("description", ""),
            "path": str(path), "origin": origin, "clawd": (path / ".clawd").exists()}


def skills() -> list[dict]:
    root = claude_dir() / "skills"
    if not root.is_dir():
        return []
    return [_skill_info(p, "usuario") for p in sorted(root.iterdir()) if (p / "SKILL.md").exists()]


def bundled_skills() -> list[dict]:
    if not BUNDLED_SKILLS.is_dir():
        return []
    return [_skill_info(p, "clawd") for p in sorted(BUNDLED_SKILLS.iterdir()) if (p / "SKILL.md").exists()]


def install_skill(name: str) -> tuple[bool, str]:
    src = BUNDLED_SKILLS / name
    if not (src / "SKILL.md").exists():
        return False, "Esa skill no viene con Clawd."
    dst = claude_dir() / "skills" / name
    if dst.exists() and not (dst / ".clawd").exists():
        return False, "Ya tienes una skill con ese nombre; no la piso."
    shutil.rmtree(dst, ignore_errors=True)
    shutil.copytree(src, dst)
    (dst / ".clawd").write_text("instalada por Clawd\n")
    return True, f"Skill {name} instalada. Claude la usará cuando la tarea lo amerite."


def install_all_skills() -> list[tuple[str, bool, str]]:
    return [(s["dir"], *install_skill(s["dir"])) for s in bundled_skills()]


def remove_skill(name: str) -> tuple[bool, str]:
    dst = claude_dir() / "skills" / name
    if not (dst / ".clawd").exists():
        return False, "Solo borro skills que instaló o creó Clawd."
    shutil.rmtree(dst, ignore_errors=True)
    return True, f"Skill {name} eliminada."


def create_skill(name: str, description: str, instructions: str) -> tuple[bool, str]:
    slug = re.sub(r"[^a-z0-9-]+", "-", name.lower()).strip("-")[:48]
    if not slug or not description.strip() or not instructions.strip():
        return False, "Completa nombre, cuándo usarla e instrucciones."
    dst = claude_dir() / "skills" / slug
    if dst.exists():
        return False, "Ya existe una skill con ese nombre."
    dst.mkdir(parents=True)
    desc = " ".join(description.split()).replace('"', "'")
    (dst / "SKILL.md").write_text(f"---\nname: {slug}\ndescription: \"{desc}\"\n---\n\n# {name.strip()}\n\n"
                                  f"{instructions.strip()}\n")
    (dst / ".clawd").write_text("creada en Clawd\n")
    return True, f"Skill {slug} creada en {dst}."


# --------------------------------------------------------------------------- resumen

def summary(with_plugins: bool = True) -> dict:
    return {"plugins": installed_plugins() if with_plugins else [], "mcp": sorted(mcp_servers()),
            "skills": [s["name"] for s in skills()], "claude": bool(claude_exe()),
            "npx": bool(shutil.which("npx")), "uvx": bool(shutil.which("uvx"))}
