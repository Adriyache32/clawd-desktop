#!/usr/bin/env python3
"""Claude Code falso para tests: emite stream-json como `claude -p`."""
import json, os, sys, time
args = sys.argv[1:]
assert "-p" in args and "stream-json" in args, args
prompt = args[args.index("-p") + 1]
def out(o):
    print(json.dumps(o), flush=True)
out({"type": "system", "subtype": "init", "session_id": "sess-1234abcd", "model": "claude-test"})
out({"type": "assistant", "message": {"content": [{"type": "text", "text": "Voy a revisar el proyecto."},
     {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}})
out({"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True, "content": "boom"}]}})
if "lento" in prompt:
    time.sleep(30)
if "falla" in prompt:
    out({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": "no pude", "num_turns": 1})
    sys.exit(1)
open("hecho.txt", "w").write(prompt)
out({"type": "result", "subtype": "success", "is_error": False, "result": "Listo: " + prompt,
     "total_cost_usd": 0.0123, "num_turns": 3, "session_id": "sess-1234abcd", "permission_denials": []})
