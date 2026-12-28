"""Notificaciones de escritorio y sonidos, con degradación silenciosa."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading

SOUNDS = {
    "crit": ("dialog-warning", "/usr/share/sounds/freedesktop/stereo/dialog-warning.oga"),
    "warn": ("message-new-instant", "/usr/share/sounds/freedesktop/stereo/message-new-instant.oga"),
    "ok": ("complete", "/usr/share/sounds/freedesktop/stereo/complete.oga"),
    "info": ("message", "/usr/share/sounds/freedesktop/stereo/message.oga"),
}
URGENCY = {"crit": "critical", "warn": "normal", "ok": "low", "info": "low"}


def _bg(cmd: list[str]) -> None:
    def run():
        try:
            subprocess.run(cmd, timeout=10, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            pass
    threading.Thread(target=run, daemon=True).start()


def desktop(title: str, body: str = "", level: str = "info", icon: str | None = None) -> bool:
    if not shutil.which("notify-send"):
        return False
    cmd = ["notify-send", "-a", "Clawd", "-u", URGENCY.get(level, "normal")]
    if icon and os.path.exists(icon):
        cmd += ["-i", icon]
    _bg(cmd + [title, body])
    return True


def sound(level: str = "info") -> bool:
    name, path = SOUNDS.get(level, SOUNDS["info"])
    if shutil.which("canberra-gtk-play"):
        _bg(["canberra-gtk-play", "-i", name])
        return True
    for player in ("pw-play", "paplay"):
        if shutil.which(player) and os.path.exists(path):
            _bg([player, path])
            return True
    return False
