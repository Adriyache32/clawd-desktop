# Kit de lanzamiento (v6.4.0)

Antes de publicar: release `v6.4.0` con el `.deb` adjunto, CI en verde y
`sha256` del paquete en las notas. Responde los comentarios como mantenedor,
sin defender de más: si algo no lo hace, dilo.

## Show HN

**Título (76 caracteres):**

```text
Show HN: Clawd – a lightweight desktop copilot for coding agents
```

**Cuerpo:**

```text
I built Clawd, an unofficial Linux desktop companion for coding agents. It
started as a pixel crab that reacted to my Claude Code sessions; it is now a
small Python/GTK app that:

- shows a permission bubble with Allow / Always / Deny and a risk level
- shows which agent is working right now and on which project (Claude Code, OpenCode, Codex)
- blocks catastrophic commands through a PreToolUse hook (off / watchful / strict)
- projects the 5-hour and weekly usage limits and shows context usage
- runs background tasks with `claude -p` in their own git branch
- manages MCP servers, plugins and skills per agent (Claude Code, OpenCode, Codex)
- picks a local coder model from free RAM and unloads it with a 30s keep_alive

No Electron, no telemetry, no extra Python dependencies. Code is MIT; the
Clawd character belongs to Anthropic and is not covered by the license (NOTICE).

Honest limits: Linux only (X11/XWayland), full features only for Claude Code,
OpenCode/Codex are read-only plus extension install, no remote/mobile approval,
no native Wayland yet. Clawd on Desk (AGPL-3.0) covers far more platforms and
agents; I wanted something smaller I could audit and hack on.

Install one line:
curl -fsSL https://raw.githubusercontent.com/Adriyache32/clawd-desktop/main/get.sh | bash

Repo: https://github.com/Adriyache32/clawd-desktop
A .deb is attached to the release. Feedback on what is missing or broken is welcome.
```

## Reddit

### r/ClaudeAI

**Título:** `I built a lightweight Linux desktop copilot for Claude Code (MIT, no Electron)`

```text
After running long Claude Code sessions and missing permission prompts while
looking at another window, I built Clawd: a small Python/GTK widget that sits
on the desktop.

What it does today:
- Allow / Always / Deny from a bubble, with command risk (rm -rf, push --force, .env...)
- Guardián hook that blocks catastrophic commands even in auto mode
- usage-limit rings with projection, context alerts, stuck-loop detection
- `claude -p` background tasks in a git branch, with a queue for when the limit resets
- MCP/plugins/skills manager with backups for Claude Code, OpenCode and Codex
- optional local coder model chosen from free RAM (qwen2.5-coder:1.5b is 986 MB)

Limits, so you can decide if it is useful: Linux/X11 (XWayland) only, full
features only on Claude Code, no remote/mobile approval, no theme system.
Code is MIT; the Clawd character belongs to Anthropic (NOTICE).

Repo and one-line install:
https://github.com/Adriyache32/clawd-desktop

I am the author. Feedback and bug reports welcome.
```

### r/LocalLLaMA

**Título:** `qwen2.5-coder:1.5b chosen by free RAM, keep_alive 30s: measured 1.1 GB RSS`

```text
I added a small local-coder flow to a desktop companion I maintain:
`clawd models --coder` reads MemAvailable, picks qwen2.5-coder 0.5b / 1.5b / 7b
(3b excluded because of its research-only license), prints size + license
before downloading, and configures it as the brain.

After each response it sends keep_alive: 30s. Measured on a 7.3 GB RAM Linux
machine: llama-server RSS 1120.8 MB with qwen2.5-coder:1.5b loaded, model
unloaded after 35s, 3.87s for a short reply. Commands to reproduce are in
docs/measurements.md.

No new dependencies, Python stdlib for the CLI; the desktop UI uses GTK3.
There are still rough edges and it is Linux-only. Repo (MIT):
https://github.com/Adriyache32/clawd-desktop

I am the author; happy to hear what would make the RAM handling more reliable.
```

### r/linux

**Título:** `Clawd: a Python/GTK desktop copilot for coding agents, now with a reproducible .deb`

```text
I packaged a small Linux desktop companion as a reproducible .deb (no
Electron, no telemetry, code MIT, character notice in NOTICE).

It watches Claude Code sessions, shows permission prompts with risk levels,
blocks dangerous commands with a hook, projects usage limits, runs background
tasks in git branches, and manages MCP/skills/extensions for Claude Code,
OpenCode and Codex. The repo also includes a local coder model selector that
uses free RAM and unloads the model quickly.

Known limits: Linux/X11 + XWayland only, no native Wayland layer-shell yet,
full features only for Claude Code, and it is early software.

Repo and reproducible build script:
https://github.com/Adriyache32/clawd-desktop

Build it yourself with `packaging/build-deb.sh`; the .deb is on the release.
I am the author; feedback on packaging and Wayland is especially useful.
```

## Ficha para el registro de MCP

Clawd Desktop es hoy un **cliente/gestor** de servidores MCP, no un servidor
MCP publicado. Para no enviar una ficha engañosa al registro, esta es la ficha
borrador para cuando exista un paquete publicado (PyPI/npm) del servidor
`clawd-mcp` con herramientas de solo lectura (`clawd_doctor`, `clawd_ext_list`,
`clawd_coder_plan`):

```json
{
  "$schema": "https://static.modelcontextprotocol.io/schemas/2025-10-17/server.schema.json",
  "name": "io.github.Adriyache32/clawd-desktop",
  "description": "Read-only status, extensions and local coder recommendation from Clawd Desktop.",
  "version": "6.4.0",
  "repository": {
    "url": "https://github.com/Adriyache32/clawd-desktop",
    "source": "github"
  },
  "packages": [
    {
      "registryType": "pypi",
      "identifier": "clawd-desktop",
      "version": "6.4.0",
      "transport": { "type": "stdio" }
    }
  ]
}
```

Estado: **borrador**. No se envía al registro hasta publicar el paquete y el
servidor; mientras tanto, la instalación recomendada es `get.sh` o el `.deb`.
