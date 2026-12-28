"""Guardián de Clawd: revisa cada acción de Claude Code antes de que ocurra.

Corre como hook `PreToolUse` síncrono, sin depender de que la mascota esté
abierta, y responde en milisegundos. Funciona también en modo automático y con
--dangerously-skip-permissions: un `deny` de un hook siempre gana.

Niveles
- apagado:    no opina.
- vigilante:  bloquea lo catastrófico (rm -rf /, mkfs, fork bombs...) y obliga a
              preguntarte lo riesgoso (push --force, sudo, leer .env...).
- estricto:   además bloquea todo lo riesgoso y pregunta por comandos que no
              reconoce como seguros.

Modo autónomo (se suma a cualquier nivel): aprueba solo lo que es claramente
seguro (lecturas, comandos de solo lectura, tests y ediciones dentro del
proyecto) para que Claude no se detenga a preguntar por trivialidades.
"""
from __future__ import annotations

import os
import re

from .core import risk, short

LEVELS = {
    "off": ("Apagado", "Clawd no revisa las acciones de Claude."),
    "vigilante": ("Vigilante", "Bloquea lo catastrófico y te pregunta por lo riesgoso, incluso en modo automático."),
    "estricto": ("Estricto", "Bloquea todo lo riesgoso y pregunta por cualquier comando que no reconozca como seguro."),
}
DEFAULT_LEVEL = "vigilante"
MATCHER = "Bash|PowerShell|Edit|Write|MultiEdit|NotebookEdit|Read|Glob|Grep|WebFetch"

# Siempre se bloquean (salvo nivel apagado): no hay contexto en que convenga.
CATASTROPHIC = [
    (r"\brm\s+(-{1,2}[a-zA-Z-]*\s+)*-[a-zA-Z]*[rR][a-zA-Z]*\s+(-{1,2}[a-zA-Z-]+\s+)*(/|~/?|\$HOME/?|/\*|~/\*)(\s|$)",
     "borraría tu disco o tu carpeta personal"),
    (r"--no-preserve-root\b", "desactiva la protección de la raíz del sistema"),
    (r"\bmkfs(\.\w+)?\b", "formatea un disco"),
    (r"\bdd\s+[^|]*of=/dev/(sd|nvme|hd|mmcblk)", "sobrescribe un disco"),
    (r":\(\)\s*\{\s*:\s*\|\s*:\s*&\s*\}\s*;\s*:", "es una fork bomb"),
    (r"\bchmod\s+-R\s+0?777\s+/(\s|$)", "abre permisos de todo el sistema"),
    (r"\bchown\s+-R\s+\S+\s+/(\s|$)", "cambia el dueño de todo el sistema"),
    (r">\s*/dev/(sd|nvme)[a-z0-9]*", "escribe directo a un disco"),
    (r"\bgit\s+push\b.*\s(--force|-f)\b.*\b(main|master|production|prod)\b", "fuerza un push a la rama principal"),
]
SECRET_PATH = re.compile(r"(^|/)(\.env(\.[\w.-]+)?|id_(rsa|ed25519|ecdsa)|\.npmrc|\.pypirc|\.netrc|credentials(\.json)?|"
                         r"secrets?\.(json|ya?ml|toml)|\.aws/|\.ssh/|\.gnupg/|\.kube/config)$|(^|/)\.(ssh|aws|gnupg)/")
SECRET_CMD = re.compile(r"(cat|less|more|head|tail|bat|cp|scp|base64|xxd|strings)\s+[^|;&]*"
                        r"(\.env\b|id_rsa|id_ed25519|\.ssh/|\.aws/credentials|\.npmrc|\.netrc|\.kube/config)")
EXFIL = re.compile(r"(curl|wget|nc|ncat)\b[^|;&]*(-d\s*@|--data(-binary)?\s*@|-T\s|--upload-file|-F\s*\S*=@)")

# Comandos de solo lectura o de verificación que Modo autónomo puede aprobar solo.
SAFE_CMD = re.compile(r"""^(
    git\s+(status|diff|log|show|branch(\s+(-a|-r|--list|-v+))*|rev-parse|remote(\s+-v)?|blame|ls-files|describe|tag(\s+-l)?|stash\s+list)\b
  | (ls|ll|la|pwd|tree|wc|file|stat|du|df|which|whereis|type|whoami|date|uname|env|printenv|echo|true)\b
  | (cat|head|tail|less|grep|egrep|rg|ag|fd|sort|uniq|cut|tr|jq|yq|diff|cmp|realpath|dirname|basename)\b
  | find\b(?!.*(-delete|-exec|-execdir|-ok))
  | (python3?|node|npm|pnpm|yarn|bun|deno|go|cargo|rustc|java|ruby|php|tsc|gcc|clang)\s+(-v|-V|--version|version)\b
  | (npm|pnpm|yarn|bun)\s+(test|t|run\s+(test|lint|build|typecheck|check|format:check)|ls|list|outdated|why)\b
  | (npx\s+)?(jest|vitest|mocha|eslint|prettier\s+--check|tsc(\s+--noEmit)?|biome\s+(check|lint))\b
  | (pytest|py\.test|ruff(\s+(check|format\s+--check))?|mypy|pyright|flake8|pyflakes|black\s+--check|tox)\b
  | python3?\s+-m\s+(pytest|unittest|py_compile|mypy|ruff|pyflakes|compileall)\b
  | cargo\s+(test|check|build|clippy|fmt\s+--check|tree)\b
  | go\s+(test|build|vet|list|mod\s+(tidy|verify))\b
  | make\s+(test|check|lint|build)\b
  | (mvn|gradle|\./gradlew)\s+(test|check|verify|build)\b
  | docker\s+(ps|images|logs|inspect)\b
)""", re.VERBOSE)
SPLIT = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
REDIRECT = re.compile(r"(?<![0-9&])>{1,2}(?!\s*(/dev/null|&[12]))")


def _inside(path: str, cwd: str | None) -> bool:
    if not path or not cwd:
        return False
    p = os.path.abspath(os.path.join(cwd, os.path.expanduser(path)))
    root = os.path.abspath(cwd)
    return p == root or p.startswith(root + os.sep)


def safe_command(cmd: str) -> bool:
    """True si TODOS los tramos del comando son de solo lectura o de verificación."""
    cmd = cmd.strip()
    if not cmd or "`" in cmd or "$(" in cmd or REDIRECT.search(cmd) or SECRET_CMD.search(cmd):
        return False
    parts = [p for p in SPLIT.split(cmd) if p]
    return all(SAFE_CMD.match(re.sub(r"^(cd\s+\S+\s*&&\s*)", "", p)) or re.match(r"^cd\s+\S+$", p) for p in parts)


def evaluate(tool: str, tool_input: dict | None, cwd: str | None, level: str = DEFAULT_LEVEL,
             super_power: bool = False, extra_block: list | None = None) -> tuple[str | None, str]:
    """Devuelve (decisión, motivo). Decisión: 'deny' | 'ask' | 'allow' | None (no opina)."""
    if level not in LEVELS or level == "off":
        level = "off"
    ti = tool_input or {}
    cmd = str(ti.get("command", "")) if tool in ("Bash", "PowerShell") else ""
    path = str(ti.get("file_path") or ti.get("notebook_path") or ti.get("path") or "")

    if level != "off":
        for pattern in extra_block or []:
            try:
                if re.search(pattern, cmd or path):
                    return "deny", f"coincide con tu regla «{short(pattern, 40)}»"
            except re.error:
                continue
        if cmd:
            for pattern, why in CATASTROPHIC:
                if re.search(pattern, cmd, re.IGNORECASE):
                    return "deny", why
            if EXFIL.search(cmd):
                return ("deny" if level == "estricto" else "ask"), "sube archivos a internet"
            if SECRET_CMD.search(cmd):
                return ("deny" if level == "estricto" else "ask"), "lee un archivo con secretos"
        if path and SECRET_PATH.search(path):
            write = tool in ("Write", "Edit", "MultiEdit", "NotebookEdit")
            return ("deny" if level == "estricto" else "ask"), ("modifica" if write else "lee") + " un archivo con secretos"
        lvl, why = risk(tool, ti, cwd)
        if lvl == "alto":
            return ("deny" if level == "estricto" else "ask"), why
        if level == "estricto" and cmd and not safe_command(cmd):
            return "ask", "comando que Clawd no reconoce como seguro"

    if super_power:
        if tool in ("Read", "Glob", "Grep") and (not path or _inside(path, cwd)):
            return "allow", "lectura dentro del proyecto"
        if cmd and safe_command(cmd):
            return "allow", "comando de solo lectura o de verificación"
        if tool in ("Edit", "Write", "MultiEdit", "NotebookEdit") and _inside(path, cwd):
            return "allow", "edición dentro del proyecto"
    return None, ""


def hook_output(decision: str | None, reason: str) -> dict | None:
    if not decision:
        return None
    prefix = {"deny": "Bloqueado por el Guardián de Clawd", "ask": "El Guardián de Clawd pide confirmación",
              "allow": "Aprobado por Modo autónomo de Clawd"}[decision]
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision,
                                   "permissionDecisionReason": f"{prefix}: {reason}."}}
