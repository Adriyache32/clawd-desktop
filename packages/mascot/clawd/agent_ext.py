"""Extensiones para Claude Code, OpenCode y Codex.

Cada agente tiene su propia ruta para MCP, skills y plugins. Todo cambio de
configuración deja un respaldo `.bak-*` y se puede revertir. Los manifiestos de
plugin son solo datos: Clawd nunca ejecuta código de terceros dentro de la
mascota.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from pathlib import Path

from clawd import extensions as X

HERE = Path(__file__).resolve().parent
ALLOWED_POSES = {"idle", "alert", "code", "sad", "worried", "sleep", "music", "work"}
FORBIDDEN_KEYS = {"script", "entry", "main", "exec", "code", "hooks", "install", "postinstall", "preinstall"}
MANIFEST_DIRS = [Path.home() / ".local" / "share" / "clawd" / "plugins"]
_AGENT_NAMES = {"claude": "Claude Code", "opencode": "OpenCode", "codex": "Codex"}
_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _home() -> Path:
    return Path.home()


def claude_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or _home() / ".claude")


def claude_json() -> Path:
    if os.environ.get("CLAUDE_CONFIG_DIR"):
        return Path(os.environ["CLAUDE_CONFIG_DIR"]) / ".claude.json"
    return _home() / ".claude.json"


def opencode_dir() -> Path:
    base = os.environ.get("OPENCODE_CONFIG_DIR")
    if base:
        return Path(base)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else _home() / ".config") / "opencode"


def opencode_config() -> Path:
    return opencode_dir() / "opencode.json"


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or _home() / ".codex")


def codex_config() -> Path:
    return codex_home() / "config.toml"


def codex_skills_dir() -> Path:
    return Path(os.environ.get("CODEX_SKILLS_DIR") or _home() / ".agents" / "skills")


def skills_root(agent: str) -> Path:
    if agent == "claude":
        return claude_dir() / "skills"
    if agent == "opencode":
        return opencode_dir() / "skills"
    if agent == "codex":
        return codex_skills_dir()
    raise KeyError(f"agente desconocido: {agent}")


def _check_agent(agent: str) -> str:
    if agent not in _AGENT_NAMES:
        raise KeyError(f"agente desconocido: {agent}. Usa: {', '.join(_AGENT_NAMES)}")
    return agent


# --------------------------------------------------------------------------- utilidades

def _backup(path: Path) -> Path | None:
    if not path.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dst = path.with_name(f"{path.name}.bak-{stamp}")
    n = 1
    while dst.exists():
        n += 1
        dst = path.with_name(f"{path.name}.bak-{stamp}-{n}")
    shutil.copy2(path, dst)
    return dst


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)


def _read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path} no contiene un objeto JSON")
    return data


def _catalog_item(name: str) -> dict:
    item = next((m for m in X.MCP_CATALOG if m["name"] == name), None)
    if not item:
        raise KeyError(f"MCP desconocido: {name}. Disponibles: {', '.join(m['name'] for m in X.MCP_CATALOG)}")
    return item


def tree_sha256(path: Path) -> str:
    """Hash estable de un árbol de skill, sin el marcador `.clawd`."""
    h = hashlib.sha256()
    root = path
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root)
        if rel.name == ".clawd" or "__pycache__" in rel.parts:
            continue
        h.update(rel.as_posix().encode())
        h.update(b"\0")
        if p.is_file():
            h.update(p.read_bytes())
        h.update(b"\0")
    return h.hexdigest()


# --------------------------------------------------------------------------- MCP

def _opencode_servers(data: dict) -> dict:
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        return {}
    servers = mcp.get("servers")
    if isinstance(servers, dict):
        out = dict(servers)
        out.update({k: v for k, v in mcp.items() if k != "servers" and isinstance(v, dict)})
        return out
    return {k: v for k, v in mcp.items() if isinstance(v, dict)}


def _opencode_mcp_read() -> dict:
    try:
        return _opencode_servers(_read_json(opencode_config()))
    except (OSError, ValueError):
        return {}


def _codex_mcp_read() -> dict:
    path = codex_config()
    try:
        lines = path.read_text().splitlines()
    except OSError:
        return {}
    out: dict[str, dict] = {}
    current = None
    for line in lines:
        m = re.match(r"^\s*\[mcp_servers\.([A-Za-z0-9_-]+)\]\s*$", line)
        if m:
            current = m.group(1)
            out[current] = {}
            continue
        if line.lstrip().startswith("["):
            current = None
            continue
        if current:
            m = re.match(r'^\s*command\s*=\s*"([^"]*)"', line)
            if m:
                out[current]["command"] = m.group(1)
            m = re.match(r"^\s*args\s*=\s*\[(.*)\]\s*$", line)
            if m:
                try:
                    out[current]["args"] = json.loads("[" + m.group(1) + "]")
                except ValueError:
                    out[current]["args"] = []
    return out


def _mcp_for_agent(agent: str) -> dict:
    if agent == "claude":
        try:
            return _read_json(claude_json()).get("mcpServers") or {}
        except (OSError, ValueError):
            return {}
    if agent == "opencode":
        return _opencode_mcp_read()
    return _codex_mcp_read()


def _codex_block(name: str, item: dict) -> str:
    cmd = list(item["cmd"])
    args = ", ".join(json.dumps(a) for a in cmd[1:])
    return (f"[mcp_servers.{name}]\n"
            f"command = {json.dumps(cmd[0])}\n"
            f"args = [{args}]\n")


def _add_codex_mcp(name: str, item: dict) -> tuple[bool, str]:
    path = codex_config()
    try:
        text = path.read_text() if path.exists() else ""
    except OSError as exc:
        return False, f"No pude leer {path}: {exc}"
    if re.search(rf"^\s*\[mcp_servers\.{re.escape(name)}\]\s*$", text, re.M):
        return True, f"{name} ya estaba configurado en Codex."
    _backup(path)
    block = _codex_block(name, item)
    new = text.rstrip("\n")
    new = (new + "\n\n" if new else "") + block
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(new)
    return True, f"MCP {name} añadido a Codex ({path})."


def _remove_codex_mcp(name: str) -> tuple[bool, str]:
    path = codex_config()
    if not path.exists():
        return True, f"{name} no estaba en Codex."
    lines = path.read_text().splitlines()
    out, skipping = [], False
    removed = False
    for line in lines:
        header = re.match(r"^\s*\[([^\]]+)\]\s*$", line)
        if header and header.group(1).startswith(f"mcp_servers.{name}"):
            skipping = True
            removed = True
            continue
        if header:
            skipping = False
        if not skipping:
            out.append(line)
    if not removed:
        return True, f"{name} no estaba en Codex."
    _backup(path)
    path.write_text("\n".join(out).rstrip("\n") + "\n")
    return True, f"MCP {name} quitado de Codex."


def _save_opencode(data: dict) -> None:
    path = opencode_config()
    _backup(path)
    _write_json(path, data)


def _add_opencode_mcp(name: str, item: dict) -> tuple[bool, str]:
    path = opencode_config()
    try:
        data = _read_json(path)
    except (OSError, ValueError) as exc:
        return False, f"No toqué {path}: {exc}"
    mcp = data.get("mcp")
    if not isinstance(mcp, dict):
        mcp = {}
    if "servers" not in mcp:
        # migrar entradas planas del formato anterior, si las hay
        mcp = {"servers": {k: v for k, v in mcp.items() if isinstance(v, dict)}}
    servers = mcp.setdefault("servers", {})
    if not isinstance(servers, dict):
        return False, f"No toqué {path}: mcp.servers no es un objeto."
    entry = {"type": "local", "command": list(item["cmd"]), "enabled": True}
    if servers.get(name) == entry:
        return True, f"MCP {name} ya estaba en OpenCode."
    servers[name] = entry
    data["mcp"] = mcp
    try:
        _save_opencode(data)
    except OSError as exc:
        return False, f"No pude escribir {path}: {exc}"
    return True, f"MCP {name} añadido a OpenCode ({path})."


def _remove_opencode_mcp(name: str) -> tuple[bool, str]:
    path = opencode_config()
    try:
        data = _read_json(path)
    except (OSError, ValueError) as exc:
        return False, f"No toqué {path}: {exc}"
    mcp = data.get("mcp")
    changed = False
    if isinstance(mcp, dict):
        servers = mcp.get("servers")
        if isinstance(servers, dict) and name in servers:
            servers.pop(name)
            changed = True
        if name in mcp:
            mcp.pop(name)
            changed = True
    if not changed:
        return True, f"{name} no estaba en OpenCode."
    _save_opencode(data)
    return True, f"MCP {name} quitado de OpenCode."


def add_mcp_for(agent: str, name: str) -> tuple[bool, str]:
    _check_agent(agent)
    if not _NAME_RE.fullmatch(name or ""):
        return False, "Nombre no válido: usa letras, números, guiones o puntos."
    if agent == "claude":
        return X.add_mcp_from_catalog(name)
    try:
        item = _catalog_item(name)
    except KeyError as exc:
        return False, str(exc)
    try:
        if agent == "opencode":
            return _add_opencode_mcp(name, item)
        return _add_codex_mcp(name, item)
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"


def remove_mcp_for(agent: str, name: str) -> tuple[bool, str]:
    _check_agent(agent)
    if not _NAME_RE.fullmatch(name or ""):
        return False, "Nombre no válido: usa letras, números, guiones o puntos."
    if agent == "claude":
        return X.remove_mcp(name)
    try:
        return _remove_opencode_mcp(name) if agent == "opencode" else _remove_codex_mcp(name)
    except OSError as exc:
        return False, f"{type(exc).__name__}: {exc}"


# --------------------------------------------------------------------------- skills

def _marker(path: Path) -> dict | None:
    marker = path / ".clawd"
    if not marker.exists():
        return None
    try:
        data = json.loads(marker.read_text())
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        # marcador antiguo en texto plano creado por versiones previas
        return {"origin": "clawd", "sha256": ""} if "clawd" in marker.read_text(errors="ignore").lower() else None


def verify_skill(path: Path) -> tuple[bool, str]:
    meta = _marker(path)
    if not meta:
        return False, "La skill no tiene marcador de Clawd."
    expected = meta.get("sha256") or ""
    if not expected:
        return False, "La skill no tiene hash registrado."
    actual = tree_sha256(path)
    if actual != expected:
        return False, "El hash no coincide: la skill cambió después de instalarla."
    return True, "Hash verificado."


def _skill_info_agent(path: Path) -> dict:
    try:
        meta = X._frontmatter((path / "SKILL.md").read_text(errors="ignore"))
    except OSError:
        meta = {}
    marker = _marker(path)
    origin = "clawd" if marker or (path / ".clawd").exists() else "usuario"
    verified = verify_skill(path)[0] if marker and marker.get("sha256") else True
    return {"name": meta.get("name") or path.name, "dir": path.name,
            "description": meta.get("description", ""), "path": str(path),
            "origin": origin, "verified": verified}


def skills_for(agent: str) -> list[dict]:
    root = skills_root(_check_agent(agent))
    if not root.is_dir():
        return []
    return [_skill_info_agent(p) for p in sorted(root.iterdir()) if (p / "SKILL.md").exists()]


def install_skill_for(agent: str, name: str) -> tuple[bool, str]:
    _check_agent(agent)
    if not _NAME_RE.fullmatch(name or "") or name in (".", ".."):
        return False, "Nombre de skill no válido."
    src = X.BUNDLED_SKILLS / name
    if not (src / "SKILL.md").exists():
        return False, "Esa skill no viene con Clawd."
    root = skills_root(agent)
    dst = root / name
    if dst.exists():
        marker = dst / ".clawd"
        if not marker.exists() or _marker(dst) is None:
            return False, "Ya tienes una skill propia con ese nombre; no la piso."
    src_hash = tree_sha256(src)
    root.mkdir(parents=True, exist_ok=True)
    tmp = root / f".{name}.tmp-{os.getpid()}"
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(src, tmp)
    if dst.exists():
        shutil.rmtree(dst)
    tmp.replace(dst)
    meta = {"origin": "clawd", "sha256": src_hash}
    (dst / ".clawd").write_text(json.dumps(meta, indent=2) + "\n")
    return True, f"Skill {name} instalada en {_AGENT_NAMES[agent]} ({dst})."


def remove_skill_for(agent: str, name: str) -> tuple[bool, str]:
    _check_agent(agent)
    if not _NAME_RE.fullmatch(name or "") or name in (".", ".."):
        return False, "Nombre de skill no válido."
    dst = skills_root(agent) / name
    if not dst.exists():
        return True, f"{name} no estaba instalada."
    if not (dst / ".clawd").exists() or _marker(dst) is None:
        return False, "Solo borro skills que instaló o creó Clawd."
    shutil.rmtree(dst)
    return True, f"Skill {name} quitada de {_AGENT_NAMES[agent]}."


# --------------------------------------------------------------------------- plugins y listado

def _claude_plugins() -> list[str]:
    path = claude_dir() / "plugins" / "installed_plugins.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return []
    plugins = data.get("plugins") if isinstance(data, dict) else data
    names = []
    if isinstance(plugins, dict):
        for key in plugins:
            names.append(str(key).split("@")[0])
    elif isinstance(plugins, list):
        for item in plugins:
            if isinstance(item, dict):
                names.append(str(item.get("id") or item.get("name") or "").split("@")[0])
    return sorted({n for n in names if n})


def _dir_plugins(path: Path) -> list[str]:
    if not path.is_dir():
        return []
    out = []
    for p in sorted(path.iterdir()):
        if p.name.startswith(".") or p.name.startswith("__"):
            continue
        if p.is_file() and p.suffix in (".js", ".ts", ".mjs", ".cjs"):
            out.append(p.stem)
        elif p.is_dir():
            out.append(p.name)
    return out


def _plugins_for(agent: str) -> list[str]:
    if agent == "claude":
        return _claude_plugins()
    if agent == "opencode":
        return _dir_plugins(opencode_dir() / "plugins")
    return _dir_plugins(codex_home() / "plugins")


def extensions_for(agent: str) -> dict:
    _check_agent(agent)
    return {
        "agent": agent,
        "name": _AGENT_NAMES[agent],
        "plugins": _plugins_for(agent),
        "mcp": _mcp_for_agent(agent),
        "skills": skills_for(agent),
    }


def default_agent() -> str:
    env = os.environ.get("CLAWD_AGENT")
    if env in _AGENT_NAMES:
        return env
    try:
        from clawd import agents as A
        for key in ("claude", "opencode", "codex"):
            agent = A.AGENTS.get(key)
            if agent and agent.installed() and agent.connected():
                return key
    except Exception:  # noqa: BLE001
        pass
    return "opencode" if opencode_dir().is_dir() else "claude"


def format_listing(agent: str) -> str:
    info = extensions_for(agent)
    lines = [f"{info['name']} ({info['agent']})"]
    plugins = ", ".join(info["plugins"]) or "ninguno"
    lines.append(f"  plugins: {plugins}")
    if info["mcp"]:
        lines.append("  MCP:")
        for name in sorted(info["mcp"]):
            entry = info["mcp"][name] if isinstance(info["mcp"][name], dict) else {}
            cmd = entry.get("command")
            if isinstance(cmd, list):
                cmd = " ".join(map(str, cmd))
            detail = cmd or entry.get("url") or ""
            lines.append(f"    - {name}  [{agent}]  {detail}".rstrip())
    else:
        lines.append("  MCP: ninguno")
    if info["skills"]:
        lines.append("  skills:")
        for s in info["skills"]:
            estado = "ok" if s.get("verified") else "hash distinto"
            lines.append(f"    - {s['name']}  [{s['origin']}]  {estado}  {s['description']}".rstrip())
    else:
        lines.append("  skills: ninguna")
    return "\n".join(lines)


# --------------------------------------------------------------------------- manifiestos

def _validate_manifest(data: object) -> dict:
    if not isinstance(data, dict):
        raise ValueError("clawd-plugin.json debe ser un objeto JSON")
    bad = sorted(set(data) & FORBIDDEN_KEYS)
    if bad:
        raise ValueError(f"El manifiesto no puede declarar código ejecutable: {', '.join(bad)}")
    name = data.get("name")
    if not isinstance(name, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,48}", name):
        raise ValueError("name debe ser minúsculas, números o guiones")
    version = data.get("version")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("version es obligatoria")
    poses = data.get("poses", [])
    if not isinstance(poses, list) or not all(isinstance(p, str) for p in poses):
        raise ValueError("poses debe ser una lista de textos")
    unknown = sorted(set(poses) - ALLOWED_POSES)
    if unknown:
        raise ValueError(f"pose desconocida: {', '.join(unknown)}. Válidas: {', '.join(sorted(ALLOWED_POSES))}")
    commands = data.get("commands", [])
    if not isinstance(commands, list) or not all(isinstance(c, str) and c.startswith("clawd ") for c in commands):
        raise ValueError("commands debe ser una lista de comandos que empiecen con 'clawd '")
    panel = data.get("panel")
    if panel is not None:
        if not isinstance(panel, dict) or not isinstance(panel.get("title", ""), str) or \
                not isinstance(panel.get("items", []), list):
            raise ValueError("panel debe ser {title: texto, items: lista}")
        if any(not isinstance(i, str) for i in panel.get("items", [])):
            raise ValueError("panel.items debe ser una lista de textos")
    return {"name": name, "version": version.strip(),
            "description": str(data.get("description", "")),
            "poses": list(poses), "commands": list(commands),
            "panel": panel if isinstance(panel, dict) else None}


def load_manifest(path: Path) -> dict:
    try:
        raw = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise ValueError(f"Manifiesto inválido en {path}: {exc}") from exc
    return _validate_manifest(raw)


def installed_manifests() -> list[dict]:
    out = []
    for root in MANIFEST_DIRS:
        if not root.is_dir():
            continue
        candidates = [root] if (root / "clawd-plugin.json").exists() else []
        candidates += [p for p in sorted(root.iterdir()) if p.is_dir() and (p / "clawd-plugin.json").exists()]
        for folder in candidates:
            try:
                out.append(load_manifest(folder / "clawd-plugin.json"))
            except ValueError:
                continue
    return out
